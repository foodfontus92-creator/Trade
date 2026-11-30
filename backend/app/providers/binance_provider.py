from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
import websockets

from app.config import Settings
from app.models import Broker, Candle, StreamState, Timeframe
from app.providers.base import MarketStreamProvider

logger = logging.getLogger(__name__)


class BinanceStreamProvider(MarketStreamProvider):
    """
    Official public WebSocket connector for Binance (wss://stream.binance.com:9443).
    Seeds real historical klines via Binance REST API for instant deterministic indicator warmup,
    then streams live 1m and 5m kline updates with server-clock synchronization.
    """

    broker = Broker.BINANCE

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings.binance_symbol_list)
        self._settings = settings
        self._task: Optional[asyncio.Task[None]] = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        self._stop_event.clear()
        self.state = StreamState.CONNECTING
        self.status_label = "Conectando a Binance..."
        self._task = asyncio.create_task(self._run_loop(), name="binance-ws-provider")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self.state = StreamState.OFFLINE
        self.status_label = "Flujo detenido"

    async def _seed_history(self) -> None:
        """Fetch real historical klines from Binance public REST API to warm up EMA50/RSI14/ATR14/RVOL."""
        headers: dict[str, str] = {}
        api_key = self._settings.binance_api_key.get_secret_value().strip()
        if api_key:
            headers["X-MBX-APIKEY"] = api_key

        base_url = self._settings.binance_rest_url.rstrip("/")
        async with httpx.AsyncClient(timeout=12.0, headers=headers) as client:
            for symbol in self.symbols:
                for tf in (Timeframe.M1, Timeframe.M5):
                    if self._stop_event.is_set():
                        return
                    try:
                        resp = await client.get(
                            f"{base_url}/fapi/v1/klines",
                            params={"symbol": symbol, "interval": tf.value, "limit": 100},
                        )
                        resp.raise_for_status()
                        rows = resp.json()
                        candles: list[Candle] = []
                        for row in rows:
                            open_ms = int(row[0])
                            close_ms = int(row[6])
                            open_dt = datetime.fromtimestamp(open_ms / 1000.0, tz=timezone.utc)
                            close_dt = datetime.fromtimestamp((close_ms + 1) / 1000.0, tz=timezone.utc)
                            candles.append(
                                Candle(
                                    broker=Broker.BINANCE,
                                    symbol=symbol,
                                    timeframe=tf,
                                    open_time=open_dt,
                                    close_time=close_dt,
                                    open=float(row[1]),
                                    high=float(row[2]),
                                    low=float(row[3]),
                                    close=float(row[4]),
                                    volume=float(row[5]),
                                    is_closed=True,
                                )
                            )
                        if candles:
                            self._buffer.seed(symbol, tf, candles)
                    except Exception as exc:
                        logger.warning("Binance REST seed failed for %s %s: %s", symbol, tf.value, exc)

    def _build_stream_url(self) -> str:
        streams: list[str] = []
        for sym in self.symbols:
            lower = sym.lower()
            streams.append(f"{lower}@kline_1m")
            streams.append(f"{lower}@kline_5m")
        base = self._settings.binance_ws_url.rstrip("/")
        return f"{base}/stream?streams={'/'.join(streams)}"

    async def _run_loop(self) -> None:
        backoff = 1.0
        while not self._stop_event.is_set():
            try:
                self.state = StreamState.CONNECTING
                self.status_label = "Sincronizando historial Binance..."
                await self._seed_history()

                ws_url = self._build_stream_url()
                logger.info("Connecting to Binance combined WebSocket (%d symbols)", len(self.symbols))
                async with websockets.connect(
                    ws_url,
                    ping_interval=20,
                    ping_timeout=20,
                    max_queue=256,
                ) as ws:
                    backoff = 1.0
                    self.state = StreamState.LIVE
                    self.status_label = "Mercado en vivo"
                    logger.info("Binance WebSocket stream active")

                    async for raw_msg in ws:
                        if self._stop_event.is_set():
                            break
                        await self._handle_message(raw_msg)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.state = StreamState.CONNECTING
                self.status_label = "Reconectando a Binance..."
                logger.warning("Binance WebSocket error: %s. Reconnecting in %.1fs", exc, backoff)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass
                backoff = min(backoff * 2.0, 30.0)

    async def _handle_message(self, raw_msg: str | bytes) -> None:
        try:
            envelope = json.loads(raw_msg)
            data = envelope.get("data", envelope)
            if data.get("e") != "kline":
                return

            event_ms = int(data["E"])
            server_time = datetime.fromtimestamp(event_ms / 1000.0, tz=timezone.utc)
            self._clock_offset_seconds = (
                event_ms / 1000.0 - datetime.now(timezone.utc).timestamp()
            )

            k = data["k"]
            symbol = str(k["s"]).upper()
            tf_str = str(k["i"])
            if tf_str not in ("1m", "5m"):
                return

            tf = Timeframe(tf_str)
            open_dt = datetime.fromtimestamp(int(k["t"]) / 1000.0, tz=timezone.utc)
            close_dt = open_dt + timedelta(seconds=tf.seconds)

            candle = Candle(
                broker=Broker.BINANCE,
                symbol=symbol,
                timeframe=tf,
                open_time=open_dt,
                close_time=close_dt,
                open=float(k["o"]),
                high=float(k["h"]),
                low=float(k["l"]),
                close=float(k["c"]),
                volume=float(k["v"]),
                is_closed=bool(k["x"]),
            )
            await self._emit(candle, server_time)
        except Exception as exc:
            logger.debug("Skipped malformed Binance kline payload: %s", exc)
