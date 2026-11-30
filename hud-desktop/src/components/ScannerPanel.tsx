import React from "react";
import { Clock, TrendingDown, TrendingUp, Radar } from "lucide-react";
import {
  formatCountdown,
  formatPrice,
  type MarketDiagnostic,
} from "../types/market";

interface ScannerPanelProps {
  diagnostic: MarketDiagnostic | null;
}

export const ScannerPanel: React.FC<ScannerPanelProps> = ({ diagnostic }) => {
  const score = diagnostic?.confidence_score ?? 0;
  const direction = diagnostic?.direction ?? "NEUTRAL";
  const actionable = diagnostic?.actionable ?? false;
  const quality = diagnostic?.signal_quality ?? "BAJA";
  const secondsLeft = diagnostic?.seconds_remaining ?? 0;
  const duration = diagnostic?.candle_duration_seconds ?? 60;
  const progressPct = Math.max(0, Math.min(100, ((duration - secondsLeft) / duration) * 100));
  const urgentWindow = secondsLeft <= 10 && diagnostic?.stream_state === "LIVE";

  const isBuy = actionable && direction === "BUY";
  const isSell = actionable && direction === "SELL";

  const actionLabel = isBuy
    ? "COMPRA / CALL"
    : isSell
      ? "VENTA / PUT"
      : "ANALIZANDO MERCADO...";

  const accentText = isBuy
    ? "text-[#00E676]"
    : isSell
      ? "text-[#FF4D6A]"
      : score >= 75
        ? "text-amber-400"
        : "text-slate-200";

  const barColor = isBuy
    ? "bg-[#00E676]"
    : isSell
      ? "bg-[#FF4D6A]"
      : score >= 75
        ? "bg-amber-400"
        : "bg-slate-500";

  const qualityBadgeClass =
    quality === "ALTA"
      ? "bg-emerald-500/15 text-[#00E676] border-emerald-500/30"
      : quality === "MEDIA"
        ? "bg-amber-500/15 text-amber-400 border-amber-500/30"
        : "bg-slate-800/80 text-slate-400 border-slate-700/60";

  const volLabel = diagnostic?.broker === "IQOPTION" ? "TICK VOL" : "RVOL";

  return (
    <section className="hud-panel flex flex-col gap-3 rounded-xl p-3.5">
      {/* Header Row: Direction Action Label + Synchronized Candle Clock */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          {isBuy ? (
            <TrendingUp className="h-4 w-4 shrink-0 text-[#00E676]" />
          ) : isSell ? (
            <TrendingDown className="h-4 w-4 shrink-0 text-[#FF4D6A]" />
          ) : (
            <Radar className="h-4 w-4 shrink-0 text-slate-400" />
          )}
          <span
            className={`truncate text-xs font-bold uppercase tracking-[0.1em] ${accentText}`}
          >
            {actionLabel}
          </span>
        </div>

        {/* Synchronized Candle Countdown */}
        <div
          className={`flex items-center gap-1.5 rounded-md px-2 py-0.5 font-mono text-xs font-bold tabular-nums border ${
            urgentWindow
              ? "bg-amber-500/15 text-amber-300 border-amber-500/40"
              : "bg-slate-900/90 text-slate-200 border-slate-700/70"
          }`}
          title="Cuenta regresiva sincronizada de vela"
        >
          <Clock className="h-3 w-3 opacity-80" />
          <span>{formatCountdown(secondsLeft)}</span>
        </div>
      </div>

      {/* Giant Confluence Score + Live Price */}
      <div className="flex items-end justify-between">
        <div className="flex items-baseline gap-1.5">
          <span
            className={`font-mono text-4xl font-bold leading-none tracking-tight tabular-nums ${accentText}`}
          >
            {score}
          </span>
          <span className="font-mono text-sm font-medium text-slate-500">/ 100</span>
        </div>

        <div className="flex flex-col items-end">
          <span className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
            {diagnostic?.symbol ?? "—"} · Precio
          </span>
          <span className="font-mono text-base font-semibold tabular-nums text-slate-100">
            {formatPrice(diagnostic?.price, diagnostic?.broker)}
          </span>
        </div>
      </div>

      {/* Confluence Intensity Bar */}
      <div className="flex flex-col gap-1.5">
        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-900/90 border border-slate-800">
          <div
            className={`h-full rounded-full transition-all duration-300 ${barColor}`}
            style={{ width: `${Math.max(4, score)}%` }}
          />
        </div>
        {/* Subtle Candle Clock Progress Hairline */}
        <div className="h-0.5 w-full overflow-hidden rounded-full bg-slate-800/70">
          <div
            className={`h-full transition-all duration-500 ${
              urgentWindow ? "bg-amber-400" : "bg-slate-400/60"
            }`}
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </div>

      {/* Detected Pattern Tag + Signal Quality */}
      <div className="flex items-center justify-between gap-2 rounded-lg bg-slate-900/75 px-2.5 py-2 border border-slate-800/90">
        <div className="flex flex-col min-w-0">
          <span className="text-[9px] font-semibold uppercase tracking-[0.12em] text-slate-500">
            Patrón Detectado
          </span>
          <span className="truncate text-xs font-medium text-slate-200">
            {diagnostic?.pattern_reason ?? "Esperando flujo de mercado"}
          </span>
        </div>

        <span
          className={`shrink-0 rounded-md border px-2 py-0.5 text-[10px] font-bold tracking-wider ${qualityBadgeClass}`}
        >
          {quality}
        </span>
      </div>

      {/* Real Technical Telemetry Strip */}
      <div className="grid grid-cols-3 gap-2 pt-0.5">
        <div className="rounded-lg bg-slate-900/60 px-2.5 py-1.5 border border-slate-800/70">
          <div className="text-[9px] font-semibold uppercase tracking-wider text-slate-500">
            RSI 14
          </div>
          <div className="font-mono text-xs font-semibold tabular-nums text-slate-200">
            {diagnostic?.rsi_value !== null && diagnostic?.rsi_value !== undefined
              ? diagnostic.rsi_value.toFixed(1)
              : "—"}
          </div>
        </div>

        <div className="rounded-lg bg-slate-900/60 px-2.5 py-1.5 border border-slate-800/70">
          <div className="text-[9px] font-semibold uppercase tracking-wider text-slate-500">
            {volLabel}
          </div>
          <div
            className={`font-mono text-xs font-semibold tabular-nums ${
              (diagnostic?.rvol_value ?? 0) >= 1.6 ? "text-[#00E676]" : "text-slate-200"
            }`}
          >
            {diagnostic?.rvol_value !== null && diagnostic?.rvol_value !== undefined
              ? `${diagnostic.rvol_value.toFixed(2)}x`
              : "—"}
          </div>
        </div>

        <div className="rounded-lg bg-slate-900/60 px-2.5 py-1.5 border border-slate-800/70">
          <div className="text-[9px] font-semibold uppercase tracking-wider text-slate-500">
            EMA 9/21
          </div>
          <div
            className={`text-xs font-semibold ${
              diagnostic?.ema_trend === "ALCISTA"
                ? "text-[#00E676]"
                : diagnostic?.ema_trend === "BAJISTA"
                  ? "text-[#FF4D6A]"
                  : "text-slate-300"
            }`}
          >
            {diagnostic?.ema_trend ?? "—"}
          </div>
        </div>
      </div>
    </section>
  );
};
