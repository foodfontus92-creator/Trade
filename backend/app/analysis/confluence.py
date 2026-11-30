from __future__ import annotations

from typing import Sequence

import pandas as pd

from app.analysis.indicators import compute_indicators
from app.analysis.patterns import detect_patterns
from app.models import (
    Broker,
    Candle,
    ConfluenceResult,
    Direction,
    IndicatorSnapshot,
    PatternMatch,
    SignalQuality,
)


def _score_direction(
    side: Direction,
    df: pd.DataFrame,
    ind: IndicatorSnapshot,
    patterns: list[PatternMatch],
    broker: Broker,
) -> tuple[int, list[str]]:
    """Evaluate technical confluence (0..100) for a given directional side (BUY or SELL)."""
    score = 0
    reasons: list[str] = []

    curr = df.iloc[-1]
    prev = df.iloc[-2]
    close_p = float(curr["close"])
    open_p = float(curr["open"])
    high_p = float(curr["high"])
    low_p = float(curr["low"])
    prev_rsi = float(prev["rsi14"]) if pd.notna(prev["rsi14"]) else ind.rsi14
    rsi_slope = ind.rsi14 - prev_rsi

    is_buy = side == Direction.BUY

    # 1. EMA Alignment (9 / 21 / 50) — max 25 pts
    ema_aligned = (ind.ema9 > ind.ema21) if is_buy else (ind.ema9 < ind.ema21)
    if ema_aligned:
        score += 15
        spread = abs(ind.ema9 - ind.ema21)
        macro_aligned = (ind.ema21 > ind.ema50) if is_buy else (ind.ema21 < ind.ema50)
        if macro_aligned and spread >= ind.atr14 * 0.05:
            score += 10
            reasons.append("Alineación EMA 9/21/50")
        elif macro_aligned:
            score += 6
            reasons.append("Cruce EMA 9/21")
        else:
            reasons.append("Impulso EMA 9/21")

    # 2. Price Position vs VWAP & EMA 50 — max 20 pts
    above_vwap = close_p > ind.vwap if is_buy else close_p < ind.vwap
    above_ema50 = close_p > ind.ema50 if is_buy else close_p < ind.ema50
    if above_vwap:
        score += 10
    if above_ema50:
        score += 10
    if above_vwap and above_ema50:
        reasons.append("Sobre VWAP y EMA50" if is_buy else "Bajo VWAP y EMA50")
    elif above_vwap:
        reasons.append("Soporte VWAP" if is_buy else "Resistencia VWAP")

    # 3. RSI (14) Rejection or Momentum Zones — max 20 pts
    rsi_pts = 0
    if is_buy:
        if ind.rsi14 <= 34.0 and rsi_slope >= 0.0:
            rsi_pts = 20
            reasons.append(f"Rechazo RSI Sobreventa ({ind.rsi14:.1f})")
        elif 48.0 <= ind.rsi14 <= 66.0:
            rsi_pts = 15 + (5 if rsi_slope > 0.25 else 0)
        elif 34.0 < ind.rsi14 < 48.0 and rsi_slope > 0.8:
            rsi_pts = 12
    else:
        if ind.rsi14 >= 66.0 and rsi_slope <= 0.0:
            rsi_pts = 20
            reasons.append(f"Rechazo RSI Sobrecompra ({ind.rsi14:.1f})")
        elif 34.0 <= ind.rsi14 <= 52.0:
            rsi_pts = 15 + (5 if rsi_slope < -0.25 else 0)
        elif 52.0 < ind.rsi14 < 66.0 and rsi_slope < -0.8:
            rsi_pts = 12
    score += min(rsi_pts, 20)

    # 4. Real Price-Action Candle Patterns — max 25 pts
    side_patterns = [p for p in patterns if p.direction == side]
    if side_patterns:
        best_pattern = max(side_patterns, key=lambda p: p.weight)
        score += best_pattern.weight
        reasons.insert(0, best_pattern.name)
    else:
        total_range = high_p - low_p
        body = abs(close_p - open_p)
        if total_range > 0:
            directional_bar = (close_p > open_p) if is_buy else (close_p < open_p)
            if directional_bar and (body / total_range) >= 0.62:
                score += 8
                reasons.append("Vela de Impulso Alcista" if is_buy else "Vela de Impulso Bajista")

    # 5. Relative Volume / Relative Tick Volume — max 10 pts
    vol_label = "Tick Vol" if broker == Broker.IQOPTION else "RVOL"
    if ind.rvol >= 1.6:
        score += 10
        if not any(vol_label in r for r in reasons):
            reasons.append(f"{vol_label} {ind.rvol:.2f}x")
    elif ind.rvol >= 1.25:
        score += 6
    elif ind.rvol >= 1.0:
        score += 3
    elif broker == Broker.BINANCE and ind.rvol < 0.80:
        score = max(0, score - 10)

    return min(score, 100), reasons


def evaluate_confluence(
    candles: Sequence[Candle],
    broker: Broker,
    confidence_threshold: int = 80,
) -> ConfluenceResult | None:
    """
    Compute deterministic indicators, patterns, and 0-100 confluence score.
    Only marks a signal as actionable when confidence_score >= confidence_threshold (80).
    """
    computed = compute_indicators(candles)
    if computed is None:
        return None

    indicators, df = computed
    patterns = detect_patterns(df, indicators, broker)

    buy_score, buy_reasons = _score_direction(Direction.BUY, df, indicators, patterns, broker)
    sell_score, sell_reasons = _score_direction(Direction.SELL, df, indicators, patterns, broker)

    if buy_score > sell_score:
        best_score = buy_score
        direction = Direction.BUY
        reasons = buy_reasons
    elif sell_score > buy_score:
        best_score = sell_score
        direction = Direction.SELL
        reasons = sell_reasons
    else:
        best_score = buy_score
        direction = Direction.NEUTRAL
        reasons = []

    if best_score >= 85:
        quality = SignalQuality.HIGH
    elif best_score >= confidence_threshold:
        quality = SignalQuality.MEDIUM
    else:
        quality = SignalQuality.LOW

    actionable = best_score >= confidence_threshold and direction != Direction.NEUTRAL

    if reasons:
        pattern_reason = " + ".join(reasons[:2])
    else:
        pattern_reason = "Estructura en consolidación"

    return ConfluenceResult(
        confidence_score=best_score,
        direction=direction if actionable else Direction.NEUTRAL,
        signal_quality=quality,
        pattern_reason=pattern_reason,
        actionable=actionable,
        indicators=indicators,
    )


def compute_binance_levels(
    direction: Direction,
    entry_price: float,
    atr14: float,
    sl_mult: float = 1.6,
    tp_mult: float = 2.8,
) -> tuple[float | None, float | None]:
    """
    Compute volatility-adjusted SL and TP for Binance Futures.
    Enforces a minimum distance floor so Taker fees (~0.10% round-trip) are always covered.
    """
    if direction not in (Direction.BUY, Direction.SELL) or entry_price <= 0 or atr14 <= 0:
        return None, None

    decimals = 2 if entry_price >= 100 else (4 if entry_price >= 1 else 6)

    min_sl_dist = entry_price * 0.0012
    min_tp_dist = entry_price * 0.0022

    sl_dist = max(sl_mult * atr14, min_sl_dist)
    tp_dist = max(tp_mult * atr14, min_tp_dist)

    if direction == Direction.BUY:
        sl = max(entry_price - sl_dist, entry_price * 0.0001)
        tp = entry_price + tp_dist
    else:
        sl = entry_price + sl_dist
        tp = max(entry_price - tp_dist, entry_price * 0.0001)

    return round(sl, decimals), round(tp, decimals)