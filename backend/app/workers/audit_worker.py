from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional

from app.database import Database
from app.models import Broker, Candle, SignalRecord, SignalStatus
from app.providers.base import MarketStreamProvider

logger = logging.getLogger(__name__)

ResolutionCallback = Callable[[SignalRecord], Awaitable[None]]


def evaluate_binance_signal(
    signal: SignalRecord,
    candle: Candle,
) -> tuple[SignalStatus, float] | None:
    """
    Evaluate a PENDING Binance signal against real-time candle ticks.
    To avoid false triggers from wicks that happened before signal creation,
    the signal's own entry candle is evaluated strictly on live close price,
    while subsequent candles check high/low touches as well.
    """
    if signal.stop_loss is None or signal.take_profit is None:
        return None
    if candle.open_time < signal.candle_open_time:
        return None

    same_candle = candle.open_time == signal.candle_open_time
    price_close = candle.close
    price_high = price_close if same_candle else candle.high
    price_low = price_close if same_candle else candle.low

    if signal.direction == "BUY":
        hit_tp = price_high >= signal.take_profit
        hit_sl = price_low <= signal.stop_loss
        if hit_tp and hit_sl:
            return SignalStatus.LOSS, signal.stop_loss
        if hit_tp:
            return SignalStatus.WIN, price_close if price_close >= signal.take_profit else signal.take_profit
        if hit_sl:
            return SignalStatus.LOSS, price_close if price_close <= signal.stop_loss else signal.stop_loss
    else:
        hit_tp = price_low <= signal.take_profit
        hit_sl = price_high >= signal.stop_loss
        if hit_tp and hit_sl:
            return SignalStatus.LOSS, signal.stop_loss
        if hit_tp:
            return SignalStatus.WIN, price_close if price_close <= signal.take_profit else signal.take_profit
        if hit_sl:
            return SignalStatus.LOSS, price_close if price_close >= signal.stop_loss else signal.stop_loss

    return None


def evaluate_iqoption_expiration(
    signal: SignalRecord,
    closing_price: float,
) -> SignalStatus:
    """Compare exact expiration closing price against entry_price for IQ Option binary/digital audit."""
    if signal.direction == "BUY":
        return SignalStatus.WIN if closing_price > signal.entry_price else SignalStatus.LOSS
    return SignalStatus.WIN if closing_price < signal.entry_price else SignalStatus.LOSS


class AuditWorker:
    """
    Automatic signal evaluator persisting real WIN/LOSS outcomes into PostgreSQL:
      - Binance: live tick monitoring until Take Profit (WIN) or Stop Loss (LOSS).
      - IQ Option: exact 60s / 300s expiration timer synchronized with broker clock.
    """

    def __init__(
        self,
        db: Database,
        providers: dict[Broker, MarketStreamProvider],
        on_resolution: Optional[ResolutionCallback] = None,
    ) -> None:
        self._db = db
        self._providers = providers
        self._on_resolution = on_resolution
        self._pending: dict[int, SignalRecord] = {}
        self._lock = asyncio.Lock()
        self._task: Optional[asyncio.Task[None]] = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        self._stop_event.clear()
        existing = await self._db.get_pending_signals()
        async with self._lock:
            for sig in existing:
                self._pending[sig.id] = sig
        logger.info("AuditWorker loaded %d pending signal(s)", len(existing))
        self._task = asyncio.create_task(self._iq_expiration_loop(), name="iq-audit-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def track_signal(self, signal: SignalRecord) -> None:
        if signal.status != SignalStatus.PENDING:
            return
        async with self._lock:
            self._pending[signal.id] = signal

    async def on_candle_update(self, candle: Candle, server_time: datetime) -> None:
        """Immediately evaluate matching Binance PENDING signals on every real-time price tick."""
        if candle.broker != Broker.BINANCE:
            return

        async with self._lock:
            candidates = [
                sig
                for sig in self._pending.values()
                if sig.broker == Broker.BINANCE and sig.symbol == candle.symbol
            ]

        for sig in candidates:
            outcome = evaluate_binance_signal(sig, candle)
            if outcome is not None:
                status, resolved_price = outcome
                await self._finalize(sig.id, status, resolved_price, server_time)

    async def _iq_expiration_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self._check_iq_expirations()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("IQ Option audit check error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=0.25)
            except asyncio.TimeoutError:
                pass

    async def _check_iq_expirations(self) -> None:
        iq_provider = self._providers.get(Broker.IQOPTION)
        now = iq_provider.get_server_time() if iq_provider is not None else datetime.now(timezone.utc)

        async with self._lock:
            due_signals = [
                sig
                for sig in self._pending.values()
                if sig.broker == Broker.IQOPTION and sig.expires_at is not None and now >= sig.expires_at
            ]

        for sig in due_signals:
            closing_price = iq_provider.get_latest_price(sig.symbol) if iq_provider is not None else None
            if closing_price is None:
                # Wait until live stream reports a real closing price (zero mock fallback)
                continue
            status = evaluate_iqoption_expiration(sig, closing_price)
            await self._finalize(sig.id, status, closing_price, now)

    async def _finalize(
        self,
        signal_id: int,
        status: SignalStatus,
        resolved_price: float,
        resolved_at: datetime,
    ) -> None:
        async with self._lock:
            if signal_id not in self._pending:
                return
            self._pending.pop(signal_id, None)

        resolved = await self._db.resolve_signal(
            signal_id=signal_id,
            status=status,
            resolved_price=resolved_price,
            resolved_at=resolved_at,
        )
        if resolved is not None:
            logger.info(
                "Audited %s %s %s -> %s (entry=%.6f, resolved=%.6f)",
                resolved.broker.value,
                resolved.symbol,
                resolved.direction,
                resolved.status.value,
                resolved.entry_price,
                resolved_price,
            )
            if self._on_resolution is not None:
                await self._on_resolution(resolved)
