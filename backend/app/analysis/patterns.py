from __future__ import annotations

import pandas as pd

from app.models import Broker, Direction, IndicatorSnapshot, PatternMatch


def _check_ema_vwap_rejection(
    direction: Direction,
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    indicators: IndicatorSnapshot,
) -> str | None:
    """Detect whether the candle wick tested and rejected EMA 21 or VWAP."""
    tol = indicators.atr14 * 0.18
    body_low = min(open_p, close_p)
    body_high = max(open_p, close_p)

    if direction == Direction.BUY:
        if low_p <= indicators.ema21 + tol and body_low >= indicators.ema21 - tol * 0.5 and close_p > indicators.ema21:
            return "Rechazo EMA21"
        if low_p <= indicators.vwap + tol and body_low >= indicators.vwap - tol * 0.5 and close_p > indicators.vwap:
            return "Rechazo VWAP"
    elif direction == Direction.SELL:
        if high_p >= indicators.ema21 - tol and body_high <= indicators.ema21 + tol * 0.5 and close_p < indicators.ema21:
            return "Rechazo EMA21"
        if high_p >= indicators.vwap - tol and body_high <= indicators.vwap + tol * 0.5 and close_p < indicators.vwap:
            return "Rechazo VWAP"
    return None


def detect_patterns(
    df: pd.DataFrame,
    indicators: IndicatorSnapshot,
    broker: Broker,
) -> list[PatternMatch]:
    """
    Detect real price-action patterns on the active/latest OHLCV series:
      - Pin Bar (wick > 60% of candle range)
      - Engulfing (Envolvente Alcista / Bajista)
      - Volume/Tick Breakout (Ruptura con Volumen / Tick Vol > 1.6x)
    """
    if len(df) < 12:
        return []

    curr = df.iloc[-1]
    prev = df.iloc[-2]
    lookback = df.iloc[-11:-1]

    o = float(curr["open"])
    h = float(curr["high"])
    l = float(curr["low"])
    c = float(curr["close"])
    po = float(prev["open"])
    pc = float(prev["close"])

    total_range = h - l
    if total_range <= 0.0:
        return []

    body = abs(c - o)
    prev_body = abs(pc - po)
    upper_wick = h - max(o, c)
    lower_wick = min(o, c) - l

    body_ratio = body / total_range
    upper_wick_ratio = upper_wick / total_range
    lower_wick_ratio = lower_wick / total_range

    vol_label = "Tick Vol" if broker == Broker.IQOPTION else "Volumen"
    matches: list[PatternMatch] = []

    # 1. Pin Bar (wick > 60% of full range)
    if lower_wick_ratio > 0.60 and body_ratio <= 0.30 and upper_wick_ratio <= 0.22:
        rej = _check_ema_vwap_rejection(Direction.BUY, o, h, l, c, indicators)
        name = f"Pin Bar Alcista + {rej}" if rej else "Pin Bar Alcista"
        matches.append(
            PatternMatch(
                name=name,
                direction=Direction.BUY,
                weight=25 if rej else 22,
                ema_vwap_rejection=bool(rej),
            )
        )
    elif upper_wick_ratio > 0.60 and body_ratio <= 0.30 and lower_wick_ratio <= 0.22:
        rej = _check_ema_vwap_rejection(Direction.SELL, o, h, l, c, indicators)
        name = f"Pin Bar Bajista + {rej}" if rej else "Pin Bar Bajista"
        matches.append(
            PatternMatch(
                name=name,
                direction=Direction.SELL,
                weight=25 if rej else 22,
                ema_vwap_rejection=bool(rej),
            )
        )

    # 2. Engulfing (Envolvente)
    if pc < po and c > o and o <= pc and c >= po and body > prev_body and body_ratio >= 0.45:
        rej = _check_ema_vwap_rejection(Direction.BUY, o, h, l, c, indicators)
        name = f"Envolvente Alcista + {rej}" if rej else "Envolvente Alcista"
        matches.append(
            PatternMatch(
                name=name,
                direction=Direction.BUY,
                weight=24 if rej else 22,
                ema_vwap_rejection=bool(rej),
            )
        )
    elif pc > po and c < o and o >= pc and c <= po and body > prev_body and body_ratio >= 0.45:
        rej = _check_ema_vwap_rejection(Direction.SELL, o, h, l, c, indicators)
        name = f"Envolvente Bajista + {rej}" if rej else "Envolvente Bajista"
        matches.append(
            PatternMatch(
                name=name,
                direction=Direction.SELL,
                weight=24 if rej else 22,
                ema_vwap_rejection=bool(rej),
            )
        )

    # 3. Breakout with Relative Volume / Tick Volume > 1.6x
    if indicators.rvol > 1.6:
        recent_high = float(lookback["high"].max())
        recent_low = float(lookback["low"].min())
        close_pos = (c - l) / total_range

        if c > recent_high and c > o and close_pos >= 0.65:
            matches.append(
                PatternMatch(
                    name=f"Ruptura Alcista ({vol_label} {indicators.rvol:.2f}x)",
                    direction=Direction.BUY,
                    weight=25,
                    ema_vwap_rejection=False,
                )
            )
        elif c < recent_low and c < o and close_pos <= 0.35:
            matches.append(
                PatternMatch(
                    name=f"Ruptura Bajista ({vol_label} {indicators.rvol:.2f}x)",
                    direction=Direction.SELL,
                    weight=25,
                    ema_vwap_rejection=False,
                )
            )

    return matches
