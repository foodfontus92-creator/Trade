from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd

try:
    import pandas_ta as ta  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - fallback uses identical exact numpy/pandas formulas
    ta = None

from app.models import Candle, IndicatorSnapshot

MIN_CANDLES_REQUIRED = 55


def _ema_series(close: pd.Series, length: int) -> pd.Series:
    if ta is not None:
        result = ta.ema(close, length=length)
        if result is not None and not result.isna().all():
            return result
    return close.ewm(span=length, adjust=False, min_periods=length).mean()


def _rsi_series(close: pd.Series, length: int = 14) -> pd.Series:
    if ta is not None:
        result = ta.rsi(close, length=length)
        if result is not None and not result.isna().all():
            return result
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    avg_loss = loss.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.where(avg_loss != 0.0, 100.0)
    rsi = rsi.where((avg_gain != 0.0) | (avg_loss != 0.0), 50.0)
    return rsi


def _atr_series(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> pd.Series:
    if ta is not None:
        result = ta.atr(high=high, low=low, close=close, length=length)
        if result is not None and not result.isna().all():
            return result
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()


def _session_vwap_series(
    open_times: pd.Series,
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
) -> pd.Series:
    """Compute intraday UTC-session VWAP using cumulative typical_price * volume / cumulative volume."""
    typical_price = (high + low + close) / 3.0
    safe_vol = volume.clip(lower=0.0)
    session_day = pd.to_datetime(open_times, utc=True).dt.floor("D")
    tpv = typical_price * safe_vol
    cum_tpv = tpv.groupby(session_day).cumsum()
    cum_vol = safe_vol.groupby(session_day).cumsum()
    vwap = cum_tpv / cum_vol.replace(0.0, np.nan)
    return vwap.fillna(typical_price)


def candles_to_dataframe(candles: Sequence[Candle]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open_time": [c.open_time for c in candles],
            "open": np.array([c.open for c in candles], dtype=np.float64),
            "high": np.array([c.high for c in candles], dtype=np.float64),
            "low": np.array([c.low for c in candles], dtype=np.float64),
            "close": np.array([c.close for c in candles], dtype=np.float64),
            "volume": np.array([c.volume for c in candles], dtype=np.float64),
        }
    )


def compute_indicators(candles: Sequence[Candle]) -> tuple[IndicatorSnapshot, pd.DataFrame] | None:
    """
    Deterministically compute EMA 9, EMA 21, EMA 50, VWAP, RSI 14, ATR 14, and RVOL (20-bar).
    Returns None if insufficient real candles are available.
    """
    if len(candles) < MIN_CANDLES_REQUIRED:
        return None

    df = candles_to_dataframe(candles)
    df["ema9"] = _ema_series(df["close"], 9)
    df["ema21"] = _ema_series(df["close"], 21)
    df["ema50"] = _ema_series(df["close"], 50)
    df["vwap"] = _session_vwap_series(
        df["open_time"], df["high"], df["low"], df["close"], df["volume"]
    )
    df["rsi14"] = _rsi_series(df["close"], 14)
    df["atr14"] = _atr_series(df["high"], df["low"], df["close"], 14)

    # Relative Volume / Relative Tick Volume against the prior 20 candles (excluding current bar)
    rolling_vol_mean = df["volume"].shift(1).rolling(window=20, min_periods=5).mean()
    df["rvol"] = np.where(
        (rolling_vol_mean.notna()) & (rolling_vol_mean > 0.0),
        df["volume"] / rolling_vol_mean,
        1.0,
    )

    last = df.iloc[-1]
    required_vals = [last["ema9"], last["ema21"], last["ema50"], last["vwap"], last["rsi14"], last["atr14"]]
    if any(pd.isna(v) or not np.isfinite(float(v)) for v in required_vals):
        return None

    ema9 = float(last["ema9"])
    ema21 = float(last["ema21"])
    ema50 = float(last["ema50"])
    vwap = float(last["vwap"])
    rsi14 = float(np.clip(last["rsi14"], 0.0, 100.0))
    atr14 = max(float(last["atr14"]), float(last["close"]) * 1e-6)
    rvol = max(float(last["rvol"]), 0.0)

    ema_spread = abs(ema9 - ema21)
    if ema_spread < atr14 * 0.03:
        ema_trend = "LATERAL"
    elif ema9 > ema21:
        ema_trend = "ALCISTA"
    else:
        ema_trend = "BAJISTA"

    snapshot = IndicatorSnapshot(
        ema9=ema9,
        ema21=ema21,
        ema50=ema50,
        vwap=vwap,
        rsi14=rsi14,
        atr14=atr14,
        rvol=rvol,
        ema_trend=ema_trend,
    )
    return snapshot, df
