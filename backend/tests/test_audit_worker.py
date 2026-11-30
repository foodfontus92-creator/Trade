from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import Broker, Candle, SignalRecord, SignalStatus, Timeframe
from app.workers.audit_worker import evaluate_binance_signal, evaluate_iqoption_expiration


def _make_signal(
    broker: Broker,
    direction: str,
    entry: float,
    sl: float | None = None,
    tp: float | None = None,
    exp_min: int | None = None,
) -> SignalRecord:
    now = datetime(2026, 11, 29, 13, 0, tzinfo=timezone.utc)
    return SignalRecord(
        id=1,
        broker=broker,
        symbol="BTCUSDT" if broker == Broker.BINANCE else "EURUSD-OTC",
        timeframe=Timeframe.M1,
        direction=direction,  # type: ignore[arg-type]
        expiration_minutes=exp_min,
        confidence_score=84,
        pattern_reason="Pin Bar Alcista + Rechazo EMA21",
        entry_price=entry,
        stop_loss=sl,
        take_profit=tp,
        rsi_value=58.0,
        rvol_value=1.85,
        status=SignalStatus.PENDING,
        candle_open_time=now,
        expires_at=now + timedelta(minutes=exp_min) if exp_min else None,
        created_at=now,
    )


def test_binance_buy_hits_take_profit_win() -> None:
    sig = _make_signal(Broker.BINANCE, "BUY", entry=100.0, sl=98.5, tp=102.5)
    next_bar = Candle(
        broker=Broker.BINANCE,
        symbol="BTCUSDT",
        timeframe=Timeframe.M1,
        open_time=sig.candle_open_time + timedelta(minutes=1),
        close_time=sig.candle_open_time + timedelta(minutes=2),
        open=100.5,
        high=102.8,
        low=100.1,
        close=102.6,
        volume=200.0,
    )
    outcome = evaluate_binance_signal(sig, next_bar)
    assert outcome is not None
    status, resolved_price = outcome
    assert status == SignalStatus.WIN
    assert resolved_price >= 102.5


def test_binance_sell_hits_stop_loss() -> None:
    sig = _make_signal(Broker.BINANCE, "SELL", entry=100.0, sl=101.5, tp=97.5)
    next_bar = Candle(
        broker=Broker.BINANCE,
        symbol="BTCUSDT",
        timeframe=Timeframe.M1,
        open_time=sig.candle_open_time + timedelta(minutes=1),
        close_time=sig.candle_open_time + timedelta(minutes=2),
        open=100.2,
        high=101.7,
        low=99.9,
        close=101.6,
        volume=180.0,
    )
    outcome = evaluate_binance_signal(sig, next_bar)
    assert outcome is not None
    status, _ = outcome
    assert status == SignalStatus.LOSS


def test_iqoption_expiration_call_and_put() -> None:
    call_sig = _make_signal(Broker.IQOPTION, "BUY", entry=1.08500, exp_min=1)
    assert evaluate_iqoption_expiration(call_sig, 1.08525) == SignalStatus.WIN
    assert evaluate_iqoption_expiration(call_sig, 1.08490) == SignalStatus.LOSS

    put_sig = _make_signal(Broker.IQOPTION, "SELL", entry=1.08500, exp_min=5)
    assert evaluate_iqoption_expiration(put_sig, 1.08470) == SignalStatus.WIN
    assert evaluate_iqoption_expiration(put_sig, 1.08510) == SignalStatus.LOSS
