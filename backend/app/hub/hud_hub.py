from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import WebSocket

from app.analysis.confluence import compute_binance_levels, evaluate_confluence
from app.config import Settings
from app.database import Database
from app.models import (
    Broker,
    BrokerFilter,
    BrokerMetrics,
    Candle,
    Direction,
    HudClientCommand,
    HudUpdateMessage,
    MarketDiagnostic,
    SignalCreate,
    SignalQuality,
    SignalRecord,
    StreamState,
    Timeframe,
)
from app.providers.base import MarketStreamProvider
from app.workers.audit_worker import AuditWorker

logger = logging.getLogger(__name__)


@dataclass(eq=False)
class HudSession:
    websocket: WebSocket
    broker_filter: BrokerFilter
    symbol: str
    timeframe: Timeframe


class HudHub:
    """
    Coordinates Binance and IQ Option stream providers, deterministic confluence scoring,
    PostgreSQL signal auditing, and low-latency WebSocket fan-out to desktop HUD clients.
    """

    def __init__(
        self,
        settings: Settings,
        db: Database,
        providers: dict[Broker, MarketStreamProvider],
    ) -> None:
        self._settings = settings
        self._db = db
        self._providers = providers
        self._audit_worker = AuditWorker(
            db=db,
            providers=providers,
            on_resolution=self._on_signal_resolved,
        )
        self._diagnostics: dict[tuple[Broker, str, Timeframe], MarketDiagnostic] = {}
        self._sessions: set[HudSession] = set()
        self._metrics_cache: dict[str, BrokerMetrics] = {}
        self._recent_signals_cache: list[SignalRecord] = []
        self._persisted_candles: set[tuple[Broker, str, Timeframe, datetime]] = set()
        self._heartbeat_task: Optional[asyncio.Task[None]] = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        self._stop_event.clear()
        await self._refresh_db_caches()
        await self._audit_worker.start()

        for provider in self._providers.values():
            provider.register_callback(self._on_candle_update)
            await provider.start()

        self._heartbeat_task = asyncio.create_task(self._clock_heartbeat_loop(), name="hud-clock-heartbeat")
        logger.info("HudHub initialized with %d broker provider(s)", len(self._providers))

    async def stop(self) -> None:
        self._stop_event.set()
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None

        await self._audit_worker.stop()
        for provider in self._providers.values():
            await provider.stop()

    def available_symbols(self) -> dict[str, list[str]]:
        return {
            broker.value: list(provider.symbols)
            for broker, provider in self._providers.items()
        }

    def default_symbol_for(self, broker: Broker) -> str:
        provider = self._providers.get(broker)
        if provider and provider.symbols:
            return provider.symbols[0]
        return "BTCUSDT" if broker == Broker.BINANCE else "EURUSD-OTC"

    def resolve_valid_symbol(self, broker: Broker, symbol: Optional[str]) -> str:
        provider = self._providers.get(broker)
        allowed = provider.symbols if provider else []
        if symbol and symbol.upper() in allowed:
            return symbol.upper()
        return self.default_symbol_for(broker)

    async def register_client(self, websocket: WebSocket) -> HudSession:
        await websocket.accept()
        session = HudSession(
            websocket=websocket,
            broker_filter=BrokerFilter.BINANCE,
            symbol=self.default_symbol_for(Broker.BINANCE),
            timeframe=Timeframe.M1,
        )
        self._sessions.add(session)
        await self._send_session_snapshot(session)
        return session

    def unregister_client(self, session: HudSession) -> None:
        self._sessions.discard(session)

    async def handle_client_command(self, session: HudSession, cmd: HudClientCommand) -> None:
        if cmd.action == "ping":
            await self._safe_send(
                session,
                HudUpdateMessage(
                    type="pong",
                    selected_broker=session.broker_filter,
                    metrics=self._metrics_cache,
                    available_symbols=self.available_symbols(),
                    server_time=datetime.now(timezone.utc),
                ),
            )
            return

        if cmd.broker is not None:
            session.broker_filter = cmd.broker

        if cmd.timeframe is not None:
            session.timeframe = cmd.timeframe

        if session.broker_filter == BrokerFilter.ALL:
            target_broker = Broker.BINANCE
            if cmd.symbol:
                for b, prov in self._providers.items():
                    if cmd.symbol in prov.symbols:
                        target_broker = b
                        break
            session.symbol = self.resolve_valid_symbol(target_broker, cmd.symbol)
        else:
            target_broker = Broker(session.broker_filter.value)
            session.symbol = self.resolve_valid_symbol(target_broker, cmd.symbol)

        if cmd.action == "scan_now":
            await self._force_scan(session)

        await self._send_session_snapshot(session)

    async def _force_scan(self, session: HudSession) -> None:
        brokers_to_scan = (
            [Broker.BINANCE, Broker.IQOPTION]
            if session.broker_filter == BrokerFilter.ALL
            else [Broker(session.broker_filter.value)]
        )
        for broker in brokers_to_scan:
            provider = self._providers.get(broker)
            if provider is None:
                continue
            sym = (
                session.symbol
                if session.symbol in provider.symbols
                else self.default_symbol_for(broker)
            )
            diag = await self._compute_diagnostic(broker, sym, session.timeframe, persist=True)
            self._diagnostics[(broker, sym, session.timeframe)] = diag

    async def _on_candle_update(self, candle: Candle, server_time: datetime) -> None:
        # 1. Audit open Binance signals on live price tick
        await self._audit_worker.on_candle_update(candle, server_time)

        # 2. Compute deterministic confluence & optionally persist actionable signals
        diag = await self._compute_diagnostic(
            broker=candle.broker,
            symbol=candle.symbol,
            timeframe=candle.timeframe,
            persist=True,
        )
        self._diagnostics[(candle.broker, candle.symbol, candle.timeframe)] = diag

        # 3. Push immediately to subscribed HUD sessions
        await self._broadcast_for(candle.broker, candle.symbol, candle.timeframe)

    async def _on_signal_resolved(self, _: SignalRecord) -> None:
        await self._refresh_db_caches()
        await self._broadcast_all()

    async def _refresh_db_caches(self) -> None:
        self._metrics_cache = await self._db.get_all_broker_metrics()
        self._recent_signals_cache = await self._db.get_recent_signals(BrokerFilter.ALL, limit=12)

    async def _compute_diagnostic(
        self,
        broker: Broker,
        symbol: str,
        timeframe: Timeframe,
        persist: bool = False,
    ) -> MarketDiagnostic:
        provider = self._providers[broker]
        server_now = provider.get_server_time()
        seconds_left = provider.seconds_remaining(symbol, timeframe)
        candles = provider.get_candles(symbol, timeframe)
        latest = candles[-1] if candles else None

        if latest is None or provider.state != StreamState.LIVE:
            return MarketDiagnostic(
                broker=broker,
                symbol=symbol,
                timeframe=timeframe,
                stream_state=provider.state,
                status_label=provider.status_label,
                price=latest.close if latest else None,
                candle_open_time=latest.open_time if latest else None,
                seconds_remaining=seconds_left,
                candle_duration_seconds=timeframe.seconds,
                confidence_score=0,
                direction=Direction.NEUTRAL,
                signal_quality=SignalQuality.LOW,
                pattern_reason=(
                    "Acumulando historial de velas"
                    if provider.state == StreamState.LIVE
                    else provider.status_label
                ),
                actionable=False,
                expiration_minutes=timeframe.minutes if broker == Broker.IQOPTION else None,
                updated_at=server_now,
            )

        confluence = evaluate_confluence(
            candles=candles,
            broker=broker,
            confidence_threshold=self._settings.confidence_threshold,
        )
        if confluence is None:
            return MarketDiagnostic(
                broker=broker,
                symbol=symbol,
                timeframe=timeframe,
                stream_state=provider.state,
                status_label="Calculando indicadores...",
                price=latest.close,
                candle_open_time=latest.open_time,
                seconds_remaining=seconds_left,
                candle_duration_seconds=timeframe.seconds,
                confidence_score=0,
                direction=Direction.NEUTRAL,
                signal_quality=SignalQuality.LOW,
                pattern_reason=f"Calibrando historial ({len(candles)}/55 velas)",
                actionable=False,
                expiration_minutes=timeframe.minutes if broker == Broker.IQOPTION else None,
                updated_at=server_now,
            )

        ind = confluence.indicators
        entry_price = latest.close
        stop_loss: Optional[float] = None
        take_profit: Optional[float] = None
        expiration_minutes: Optional[int] = None

        if broker == Broker.BINANCE:
            if confluence.direction in (Direction.BUY, Direction.SELL):
                stop_loss, take_profit = compute_binance_levels(
                    direction=confluence.direction,
                    entry_price=entry_price,
                    atr14=ind.atr14,
                    sl_mult=self._settings.binance_sl_atr_mult,
                    tp_mult=self._settings.binance_tp_atr_mult,
                )
        else:
            expiration_minutes = timeframe.minutes

        # Persist audited signal when actionable (>= 75)
        if persist and confluence.actionable and confluence.direction in (Direction.BUY, Direction.SELL):
            should_emit = True
            if broker == Broker.IQOPTION:
                # IQ Option strict broker-clock emission window (:55 to :00)
                should_emit = seconds_left <= 5 or latest.is_closed

            candle_key = (broker, symbol, timeframe, latest.open_time)
            if should_emit and candle_key not in self._persisted_candles:
                expires_at = (
                    latest.close_time + timedelta(minutes=timeframe.minutes)
                    if broker == Broker.IQOPTION
                    else None
                )
                sig_create = SignalCreate(
                    broker=broker,
                    symbol=symbol,
                    timeframe=timeframe,
                    direction=confluence.direction.value,  # type: ignore[arg-type]
                    expiration_minutes=timeframe.minutes if broker == Broker.IQOPTION else None,  # type: ignore[arg-type]
                    confidence_score=confluence.confidence_score,
                    pattern_reason=confluence.pattern_reason,
                    entry_price=entry_price,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    rsi_value=round(ind.rsi14, 4),
                    rvol_value=round(ind.rvol, 4),
                    candle_open_time=latest.open_time,
                    expires_at=expires_at,
                )
                self._persisted_candles.add(candle_key)
                if len(self._persisted_candles) > 2000:
                    # Keep bounded memory footprint
                    self._persisted_candles = set(list(self._persisted_candles)[-1000:])
                inserted = await self._db.insert_signal(sig_create)
                if inserted is not None:
                    await self._audit_worker.track_signal(inserted)
                    await self._refresh_db_caches()

        return MarketDiagnostic(
            broker=broker,
            symbol=symbol,
            timeframe=timeframe,
            stream_state=provider.state,
            status_label=provider.status_label,
            price=entry_price,
            candle_open_time=latest.open_time,
            seconds_remaining=seconds_left,
            candle_duration_seconds=timeframe.seconds,
            confidence_score=confluence.confidence_score,
            direction=confluence.direction,
            signal_quality=confluence.signal_quality,
            pattern_reason=confluence.pattern_reason,
            actionable=confluence.actionable,
            entry_price=entry_price if confluence.actionable else None,
            stop_loss=stop_loss,
            take_profit=take_profit,
            expiration_minutes=expiration_minutes,
            rsi_value=round(ind.rsi14, 2),
            rvol_value=round(ind.rvol, 2),
            ema9=round(ind.ema9, 6),
            ema21=round(ind.ema21, 6),
            ema50=round(ind.ema50, 6),
            vwap=round(ind.vwap, 6),
            atr14=round(ind.atr14, 6),
            ema_trend=ind.ema_trend,
            updated_at=server_now,
        )

    async def _build_session_message(self, session: HudSession) -> HudUpdateMessage:
        active_diag: Optional[MarketDiagnostic] = None
        combined: list[MarketDiagnostic] = []

        if session.broker_filter == BrokerFilter.ALL:
            for broker in (Broker.IQOPTION, Broker.BINANCE):
                provider = self._providers[broker]
                for sym in provider.symbols[:2]:
                    key = (broker, sym, session.timeframe)
                    diag = self._diagnostics.get(key)
                    if diag is None:
                        diag = await self._compute_diagnostic(broker, sym, session.timeframe, persist=False)
                        self._diagnostics[key] = diag
                    else:
                        diag = diag.model_copy(
                            update={"seconds_remaining": provider.seconds_remaining(sym, session.timeframe)}
                        )
                    combined.append(diag)
            # Pick highest-confidence live diagnostic as headline in combined mode
            if combined:
                active_diag = max(combined, key=lambda d: (d.stream_state == StreamState.LIVE, d.confidence_score))
        else:
            broker = Broker(session.broker_filter.value)
            provider = self._providers[broker]
            key = (broker, session.symbol, session.timeframe)
            diag = self._diagnostics.get(key)
            if diag is None:
                diag = await self._compute_diagnostic(broker, session.symbol, session.timeframe, persist=False)
                self._diagnostics[key] = diag
            else:
                diag = diag.model_copy(
                    update={"seconds_remaining": provider.seconds_remaining(session.symbol, session.timeframe)}
                )
            active_diag = diag

        filtered_recent = (
            self._recent_signals_cache
            if session.broker_filter == BrokerFilter.ALL
            else [s for s in self._recent_signals_cache if s.broker.value == session.broker_filter.value]
        )

        return HudUpdateMessage(
            type="market_update",
            selected_broker=session.broker_filter,
            active_diagnostic=active_diag,
            combined_diagnostics=combined,
            metrics=self._metrics_cache,
            recent_signals=filtered_recent[:6],
            available_symbols=self.available_symbols(),
            server_time=datetime.now(timezone.utc),
        )

    async def _send_session_snapshot(self, session: HudSession) -> None:
        msg = await self._build_session_message(session)
        await self._safe_send(session, msg)

    async def _safe_send(self, session: HudSession, msg: HudUpdateMessage) -> None:
        try:
            await session.websocket.send_text(msg.model_dump_json())
        except Exception:
            self._sessions.discard(session)

    async def _broadcast_for(self, broker: Broker, symbol: str, timeframe: Timeframe) -> None:
        targets = [
            s
            for s in list(self._sessions)
            if s.timeframe == timeframe
            and (
                s.broker_filter == BrokerFilter.ALL
                or (s.broker_filter.value == broker.value and s.symbol == symbol)
            )
        ]
        if targets:
            await asyncio.gather(*(self._send_session_snapshot(s) for s in targets), return_exceptions=True)

    async def _broadcast_all(self) -> None:
        if self._sessions:
            await asyncio.gather(
                *(self._send_session_snapshot(s) for s in list(self._sessions)),
                return_exceptions=True,
            )

    async def _clock_heartbeat_loop(self) -> None:
        """Broadcast 1-second synchronized candle countdown ticks to keep HUD clocks exact."""
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                if self._sessions:
                    await self._broadcast_all()
