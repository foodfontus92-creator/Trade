from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Broker(str, Enum):
    BINANCE = "BINANCE"
    IQOPTION = "IQOPTION"


class BrokerFilter(str, Enum):
    BINANCE = "BINANCE"
    IQOPTION = "IQOPTION"
    ALL = "ALL"


class Timeframe(str, Enum):
    M1 = "1m"
    M5 = "5m"

    @property
    def seconds(self) -> int:
        return 60 if self == Timeframe.M1 else 300

    @property
    def minutes(self) -> int:
        return 1 if self == Timeframe.M1 else 5


class Direction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    NEUTRAL = "NEUTRAL"


class SignalQuality(str, Enum):
    HIGH = "ALTA"
    MEDIUM = "MEDIA"
    LOW = "BAJA"


class SignalStatus(str, Enum):
    PENDING = "PENDING"
    WIN = "WIN"
    LOSS = "LOSS"


class StreamState(str, Enum):
    LIVE = "LIVE"
    CONNECTING = "CONNECTING"
    AWAITING_AUTH = "AWAITING_AUTH"
    OFFLINE = "OFFLINE"


class Candle(BaseModel):
    """Normalized real-time OHLCV/Tick candle from either broker."""

    model_config = ConfigDict(frozen=True)

    broker: Broker
    symbol: str
    timeframe: Timeframe
    open_time: datetime
    close_time: datetime
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float = Field(ge=0)
    is_closed: bool = False


class IndicatorSnapshot(BaseModel):
    ema9: float
    ema21: float
    ema50: float
    vwap: float
    rsi14: float
    atr14: float
    rvol: float
    ema_trend: Literal["ALCISTA", "BAJISTA", "LATERAL"]


class PatternMatch(BaseModel):
    name: str
    direction: Direction
    weight: int = Field(ge=0, le=25)
    ema_vwap_rejection: bool = False


class ConfluenceResult(BaseModel):
    confidence_score: int = Field(ge=0, le=100)
    direction: Direction
    signal_quality: SignalQuality
    pattern_reason: str
    actionable: bool
    indicators: IndicatorSnapshot


class SignalCreate(BaseModel):
    broker: Broker
    symbol: str
    timeframe: Timeframe
    direction: Literal["BUY", "SELL"]
    expiration_minutes: Optional[Literal[1, 5]] = None
    confidence_score: int = Field(ge=0, le=100)
    pattern_reason: str
    entry_price: float = Field(gt=0)
    stop_loss: Optional[float] = Field(default=None, gt=0)
    take_profit: Optional[float] = Field(default=None, gt=0)
    rsi_value: float
    rvol_value: float
    candle_open_time: datetime
    expires_at: Optional[datetime] = None


class SignalRecord(BaseModel):
    id: int
    broker: Broker
    symbol: str
    timeframe: Timeframe
    direction: Literal["BUY", "SELL"]
    expiration_minutes: Optional[int] = None
    confidence_score: int
    pattern_reason: str
    entry_price: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    rsi_value: float
    rvol_value: float
    status: SignalStatus
    candle_open_time: datetime
    expires_at: Optional[datetime] = None
    resolved_price: Optional[float] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime


class BrokerMetrics(BaseModel):
    broker: BrokerFilter
    wins: int = 0
    losses: int = 0
    pending: int = 0
    total_resolved: int = 0
    win_rate: float = 0.0


class MarketDiagnostic(BaseModel):
    broker: Broker
    symbol: str
    timeframe: Timeframe
    stream_state: StreamState
    status_label: str
    price: Optional[float] = None
    candle_open_time: Optional[datetime] = None
    seconds_remaining: int = 0
    candle_duration_seconds: int = 60
    confidence_score: int = Field(default=0, ge=0, le=100)
    direction: Direction = Direction.NEUTRAL
    signal_quality: SignalQuality = SignalQuality.LOW
    pattern_reason: str = "Esperando cierre de estructura"
    actionable: bool = False
    entry_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    expiration_minutes: Optional[int] = None
    rsi_value: Optional[float] = None
    rvol_value: Optional[float] = None
    ema9: Optional[float] = None
    ema21: Optional[float] = None
    ema50: Optional[float] = None
    vwap: Optional[float] = None
    atr14: Optional[float] = None
    ema_trend: Optional[Literal["ALCISTA", "BAJISTA", "LATERAL"]] = None
    updated_at: datetime


class HudClientCommand(BaseModel):
    """Strictly validated inbound WebSocket command from the desktop HUD."""

    action: Literal["subscribe", "scan_now", "ping"]
    broker: Optional[BrokerFilter] = None
    symbol: Optional[str] = Field(default=None, max_length=32)
    timeframe: Optional[Timeframe] = None

    @field_validator("symbol")
    @classmethod
    def sanitize_symbol(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().upper()
        for ch in cleaned:
            if not (ch.isalnum() or ch in ("-", "_")):
                raise ValueError("Invalid symbol characters")
        return cleaned


class HudUpdateMessage(BaseModel):
    type: Literal["market_update", "pong", "error"] = "market_update"
    selected_broker: BrokerFilter
    active_diagnostic: Optional[MarketDiagnostic] = None
    combined_diagnostics: list[MarketDiagnostic] = Field(default_factory=list)
    metrics: dict[str, BrokerMetrics] = Field(default_factory=dict)
    recent_signals: list[SignalRecord] = Field(default_factory=list)
    available_symbols: dict[str, list[str]] = Field(default_factory=dict)
    server_time: datetime
