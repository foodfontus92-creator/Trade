from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.analysis.confluence import compute_binance_levels, evaluate_confluence
from app.analysis.indicators import compute_indicators
from app.models import Broker, Candle, Direction, SignalQuality, Timeframe


def _build_trending_candles(
    count: int = 65,
    start_price: float = 100.0,
    step: float = 0.4,
    volume: float = 100.0,
    broker: Broker = Broker.BINANCE,
) -> list[Candle]:
    base_time = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    candles: list[Candle] = []
    price = start_price
    for i in range(count):
        open_p = price
        close_p = price + step
        high_p = max(open_p, close_p) + abs(step) * 0.4
        low_p = min(open_p, close_p) - abs(step) * 0.4
        t0 = base_time + timedelta(minutes=i)
        candles.append(
            Candle(
                broker=broker,
                symbol="BTCUSDT" if broker == Broker.BINANCE else "EURUSD-OTC",
                timeframe=Timeframe.M1,
                open_time=t0,
                close_time=t0 + timedelta(minutes=1),
                open=open_p,
                high=high_p,
                low=low_p,
                close=close_p,
                volume=volume,
                is_closed=True,
            )
        )
        price = close_p
    return candles


def test_deterministic_indicators_uptrend() -> None:
    candles = _build_trending_candles(count=65, start_price=100.0, step=0.35, volume=120.0)
    res = compute_indicators(candles)
    assert res is not None
    ind, _ = res

    assert ind.ema9 > ind.ema21 > ind.ema50
    assert ind.ema_trend == "ALCISTA"
    assert ind.rsi14 > 50.0
    assert ind.atr14 > 0.0
    assert ind.rvol == pytest.approx(1.0, rel=1e-2)
    assert ind.vwap > 100.0


def test_bullish_pin_bar_ema21_rejection_high_confluence() -> None:
    # Build gentle uptrend with minor pullback so RSI stays in 48..68 momentum zone
    base_time = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    candles: list[Candle] = []
    price = 100.0
    for i in range(62):
        # Oscillating upward slope (keeps RSI around ~56 instead of 99)
        delta = 0.55 if i % 3 != 0 else -0.45
        open_p = price
        close_p = price + delta
        high_p = max(open_p, close_p) + 0.15
        low_p = min(open_p, close_p) - 0.15
        t0 = base_time + timedelta(minutes=i)
        candles.append(
            Candle(
                broker=Broker.IQOPTION,
                symbol="EURUSD-OTC",
                timeframe=Timeframe.M1,
                open_time=t0,
                close_time=t0 + timedelta(minutes=1),
                open=open_p,
                high=high_p,
                low=low_p,
                close=close_p,
                volume=50.0,
                is_closed=True,
            )
        )
        price = close_p

    # Inspect current EMA21 to craft a deterministic bullish Pin Bar rejecting EMA21 with 2x Tick Vol
    pre = compute_indicators(candles)
    assert pre is not None
    ema21 = pre[0].ema21

    last_t = candles[-1].close_time
    pin_open = price
    pin_close = price + 0.18
    pin_high = pin_close + 0.05
    pin_low = min(ema21 - 0.05, pin_open - 1.2)
    candles.append(
        Candle(
            broker=Broker.IQOPTION,
            symbol="EURUSD-OTC",
            timeframe=Timeframe.M1,
            open_time=last_t,
            close_time=last_t + timedelta(minutes=1),
            open=pin_open,
            high=pin_high,
            low=pin_low,
            close=pin_close,
            volume=105.0,  # > 1.6x Tick Vol
            is_closed=False,
        )
    )

    result = evaluate_confluence(candles, broker=Broker.IQOPTION, confidence_threshold=75)
    assert result is not None
    assert result.actionable is True
    assert result.direction == Direction.BUY
    assert result.confidence_score >= 80
    assert result.signal_quality == SignalQuality.HIGH
    assert "Pin Bar Alcista" in result.pattern_reason


def test_binance_volatility_levels_atr_multipliers() -> None:
    sl_buy, tp_buy = compute_binance_levels(Direction.BUY, entry_price=60000.0, atr14=100.0, sl_mult=1.5, tp_mult=2.5)
    assert sl_buy == pytest.approx(59850.0)
    assert tp_buy == pytest.approx(60250.0)

    sl_sell, tp_sell = compute_binance_levels(Direction.SELL, entry_price=60000.0, atr14=100.0, sl_mult=1.5, tp_mult=2.5)
    assert sl_sell == pytest.approx(60150.0)
    assert tp_sell == pytest.approx(59750.0)
