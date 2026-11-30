from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.config import Settings
from app.models import Broker, Candle, StreamState, Timeframe
from app.providers.base import MarketStreamProvider

logger = logging.getLogger(__name__)


class IQOptionStreamProvider(MarketStreamProvider):
    """
    Real-time WebSocket candle provider for IQ Option (Forex & OTC pairs).
    Authenticates exclusively via environment variables (IQ_EMAIL, IQ_PASSWORD, IQ_ACCOUNT_TYPE),
    streams live candles via get_realtime_candles, computes real Tick Volume by counting live
    price variations per candle, and synchronizes precisely with the broker's server clock.
    Zero mock data: if credentials are missing or authentication fails, reports state cleanly
    without generating synthetic prices.
    """

    broker = Broker.IQOPTION

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings.iq_symbol_list)
        self._settings = settings
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._consumer_task: Optional[asyncio.Task[None]] = None
        self._queue: asyncio.Queue[tuple[Candle, datetime]] = asyncio.Queue(maxsize=512)
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        # Per-(symbol, timeframe) live tick-variation tracker for Relative Tick Volume
        self._active_candle_open: dict[tuple[str, Timeframe], int] = {}
        self._last_quote_fingerprint: dict[tuple[str, Timeframe], tuple[float, float, float]] = {}
        self._observed_ticks: dict[tuple[str, Timeframe], int] = {}

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        if not self._settings.has_iq_credentials:
            self.state = StreamState.AWAITING_AUTH
            self.status_label = "Credenciales IQ Option pendientes"
            logger.info("IQ Option credentials not configured; provider idle (zero mock data)")
            return

        self._stop_event.clear()
        self.state = StreamState.CONNECTING
        self.status_label = "Conectando a IQ Option..."
        self._consumer_task = asyncio.create_task(self._consume_queue(), name="iqoption-queue-consumer")
        self._thread = threading.Thread(
            target=self._blocking_worker,
            name="iqoption-ws-worker",
            daemon=True,
        )
        self._thread.start()

    async def stop(self) -> None:
        self._stop_event.set()
        if self._consumer_task is not None:
            self._consumer_task.cancel()
            try:
                await self._consumer_task
            except asyncio.CancelledError:
                pass
            self._consumer_task = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
            self._thread = None
        self.state = StreamState.OFFLINE
        self.status_label = "Flujo detenido"

    async def _consume_queue(self) -> None:
        while True:
            candle, server_time = await self._queue.get()
            try:
                await self._emit(candle, server_time)
            except Exception as exc:
                logger.warning("Error dispatching IQ Option candle: %s", exc)
            finally:
                self._queue.task_done()

    def _enqueue_from_thread(self, candle: Candle, server_time: datetime) -> None:
        if self._loop is None or self._loop.is_closed():
            return

        def _put_nowait() -> None:
            if self._queue.full():
                try:
                    self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            self._queue.put_nowait((candle, server_time))

        self._loop.call_soon_threadsafe(_put_nowait)

    def _update_tick_counter(
        self,
        symbol: str,
        tf: Timeframe,
        candle_open_ts: int,
        high_p: float,
        low_p: float,
        close_p: float,
        reported_volume: float,
    ) -> float:
        """Count real price variations within the active candle to compute live Tick Volume."""
        key = (symbol, tf)
        fingerprint = (close_p, high_p, low_p)
        prev_open = self._active_candle_open.get(key)
        if prev_open != candle_open_ts:
            self._active_candle_open[key] = candle_open_ts
            self._last_quote_fingerprint[key] = fingerprint
            self._observed_ticks[key] = max(1, int(reported_volume))
        else:
            if self._last_quote_fingerprint.get(key) != fingerprint:
                self._last_quote_fingerprint[key] = fingerprint
                self._observed_ticks[key] = self._observed_ticks.get(key, 1) + 1
        return float(max(self._observed_ticks.get(key, 1), int(reported_volume)))

    def _parse_iq_candle(
        self,
        symbol: str,
        tf: Timeframe,
        raw: dict[str, Any],
        is_live: bool,
    ) -> Optional[Candle]:
        open_ts = int(raw.get("from", 0))
        if open_ts <= 0:
            return None
        open_p = float(raw.get("open", 0.0))
        close_p = float(raw.get("close", 0.0))
        high_p = float(raw.get("max", max(open_p, close_p)))
        low_p = float(raw.get("min", min(open_p, close_p)))
        if open_p <= 0 or close_p <= 0 or high_p <= 0 or low_p <= 0:
            return None

        reported_vol = float(raw.get("volume", 1.0) or 1.0)
        if is_live:
            tick_vol = self._update_tick_counter(
                symbol, tf, open_ts, high_p, low_p, close_p, reported_vol
            )
        else:
            tick_vol = max(1.0, reported_vol)

        open_dt = datetime.fromtimestamp(open_ts, tz=timezone.utc)
        close_dt = open_dt + timedelta(seconds=tf.seconds)
        now_server = self.get_server_time()
        is_closed = (not is_live) or (now_server >= close_dt)

        return Candle(
            broker=Broker.IQOPTION,
            symbol=symbol,
            timeframe=tf,
            open_time=open_dt,
            close_time=close_dt,
            open=open_p,
            high=high_p,
            low=low_p,
            close=close_p,
            volume=tick_vol,
            is_closed=is_closed,
        )

    def _blocking_worker(self) -> None:
        try:
            from iqoptionapi.stable_api import IQ_Option  # type: ignore[import-untyped]
        except ImportError:
            self.state = StreamState.OFFLINE
            self.status_label = "Conector IQ Option no disponible"
            logger.error("iqoptionapi package is not installed; IQ Option stream unavailable")
            return

        backoff = 2.0
        email = self._settings.iq_email.strip()
        password = self._settings.iq_password.get_secret_value()
        account_type = self._settings.iq_account_type

        while not self._stop_event.is_set():
            api = None
            try:
                self.state = StreamState.CONNECTING
                self.status_label = "Autenticando sesión IQ Option..."
                api = IQ_Option(email, password)
                connected, reason = api.connect()
                if not connected:
                    self.state = StreamState.AWAITING_AUTH
                    self.status_label = "Error de autenticación IQ Option"
                    logger.warning("IQ Option authentication failed: %s", reason)
                    self._stop_event.wait(min(backoff * 2.0, 30.0))
                    backoff = min(backoff * 2.0, 30.0)
                    continue

                api.change_balance(account_type)
                backoff = 2.0
                logger.info("IQ Option authenticated (%s account)", account_type)

                # Synchronize broker server clock
                server_ts = float(api.get_server_timestamp())
                self._clock_offset_seconds = server_ts - time.time()

                # Seed real historical candles & subscribe to live streams
                active_streams: list[tuple[str, Timeframe]] = []
                for sym in self.symbols:
                    for tf in (Timeframe.M1, Timeframe.M5):
                        if self._stop_event.is_set():
                            return
                        try:
                            history = api.get_candles(sym, tf.seconds, 100, int(server_ts))
                            if isinstance(history, list) and history:
                                parsed = [
                                    c
                                    for item in history
                                    if (c := self._parse_iq_candle(sym, tf, item, is_live=False)) is not None
                                ]
                                if parsed:
                                    self._buffer.seed(sym, tf, parsed)
                            api.start_candles_stream(sym, tf.seconds, 120)
                            active_streams.append((sym, tf))
                        except Exception as sym_exc:
                            logger.debug("IQ Option stream skipped for %s %s: %s", sym, tf.value, sym_exc)

                self.state = StreamState.LIVE
                self.status_label = f"Mercado en vivo ({account_type})"
                last_clock_sync = time.monotonic()

                while not self._stop_event.is_set():
                    if not api.check_connect():
                        raise ConnectionError("IQ Option WebSocket connection lost")

                    now_mono = time.monotonic()
                    if now_mono - last_clock_sync >= 15.0:
                        srv_ts = float(api.get_server_timestamp())
                        self._clock_offset_seconds = srv_ts - time.time()
                        last_clock_sync = now_mono

                    server_time = self.get_server_time()
                    for sym, tf in active_streams:
                        try:
                            realtime_map = api.get_realtime_candles(sym, tf.seconds)
                            if not isinstance(realtime_map, dict) or not realtime_map:
                                continue
                            latest_key = max(realtime_map.keys())
                            raw_candle = realtime_map[latest_key]
                            if not isinstance(raw_candle, dict):
                                continue
                            candle = self._parse_iq_candle(sym, tf, raw_candle, is_live=True)
                            if candle is not None:
                                self._enqueue_from_thread(candle, server_time)
                        except Exception as poll_exc:
                            logger.debug("IQ Option poll issue %s %s: %s", sym, tf.value, poll_exc)

                    self._stop_event.wait(0.25)

            except Exception as exc:
                self.state = StreamState.CONNECTING
                self.status_label = "Reconectando a IQ Option..."
                logger.warning("IQ Option worker interrupted: %s. Retrying in %.1fs", exc, backoff)
                self._stop_event.wait(backoff)
                backoff = min(backoff * 2.0, 30.0)
            finally:
                if api is not None:
                    for sym in self.symbols:
                        for tf in (Timeframe.M1, Timeframe.M5):
                            try:
                                api.stop_candles_stream(sym, tf.seconds)
                            except Exception:
                                pass
