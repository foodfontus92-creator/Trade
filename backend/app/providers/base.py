from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional

from app.models import Broker, Candle, StreamState, Timeframe

CandleCallback = Callable[[Candle, datetime], Awaitable[None]]


class CandleRingBuffer:
    """Thread-safe/asyncio-friendly chronological buffer of real candles per (symbol, timeframe)."""

    def __init__(self, maxlen: int = 120) -> None:
        self._maxlen = maxlen
        self._buffers: dict[tuple[str, Timeframe], deque[Candle]] = {}

    def seed(self, symbol: str, timeframe: Timeframe, candles: list[Candle]) -> None:
        key = (symbol.upper(), timeframe)
        ordered = sorted(candles, key=lambda c: c.open_time)[-self._maxlen :]
        self._buffers[key] = deque(ordered, maxlen=self._maxlen)

    def upsert(self, candle: Candle) -> None:
        key = (candle.symbol.upper(), candle.timeframe)
        buf = self._buffers.get(key)
        if buf is None:
            buf = deque(maxlen=self._maxlen)
            self._buffers[key] = buf

        if buf and buf[-1].open_time == candle.open_time:
            buf[-1] = candle
        elif not buf or candle.open_time > buf[-1].open_time:
            buf.append(candle)

    def get(self, symbol: str, timeframe: Timeframe) -> list[Candle]:
        buf = self._buffers.get((symbol.upper(), timeframe))
        return list(buf) if buf else []

    def latest(self, symbol: str, timeframe: Timeframe) -> Optional[Candle]:
        buf = self._buffers.get((symbol.upper(), timeframe))
        return buf[-1] if buf else None

    def latest_price(self, symbol: str) -> Optional[float]:
        sym = symbol.upper()
        for tf in (Timeframe.M1, Timeframe.M5):
            candle = self.latest(sym, tf)
            if candle is not None:
                return candle.close
        return None


class MarketStreamProvider(ABC):
    """Abstract real-time broker connector interface."""

    broker: Broker

    def __init__(self, symbols: list[str]) -> None:
        self.symbols: list[str] = [s.upper() for s in symbols]
        self.state: StreamState = StreamState.CONNECTING
        self.status_label: str = "Conectando al mercado..."
        self._buffer = CandleRingBuffer(maxlen=150)
        self._callbacks: list[CandleCallback] = []
        self._clock_offset_seconds: float = 0.0

    def register_callback(self, callback: CandleCallback) -> None:
        self._callbacks.append(callback)

    async def _emit(self, candle: Candle, server_time: datetime) -> None:
        self._buffer.upsert(candle)
        for cb in self._callbacks:
            await cb(candle, server_time)

    def get_candles(self, symbol: str, timeframe: Timeframe) -> list[Candle]:
        return self._buffer.get(symbol, timeframe)

    def get_latest_candle(self, symbol: str, timeframe: Timeframe) -> Optional[Candle]:
        return self._buffer.latest(symbol, timeframe)

    def get_latest_price(self, symbol: str) -> Optional[float]:
        return self._buffer.latest_price(symbol)

    def get_server_time(self) -> datetime:
        now_ts = datetime.now(timezone.utc).timestamp() + self._clock_offset_seconds
        return datetime.fromtimestamp(now_ts, tz=timezone.utc)

    def seconds_remaining(self, symbol: str, timeframe: Timeframe) -> int:
        server_now = self.get_server_time()
        candle = self.get_latest_candle(symbol, timeframe)
        if candle is not None:
            remaining = int((candle.close_time - server_now).total_seconds())
            if 0 <= remaining <= timeframe.seconds:
                return remaining
        # Fallback to exact broker-synchronized candle boundary
        period = timeframe.seconds
        elapsed = int(server_now.timestamp()) % period
        return max(0, period - elapsed)

    @abstractmethod
    async def start(self) -> None:
        """Start real-time WebSocket ingestion loop."""

    @abstractmethod
    async def stop(self) -> None:
        """Gracefully close connections and cancel background tasks."""
