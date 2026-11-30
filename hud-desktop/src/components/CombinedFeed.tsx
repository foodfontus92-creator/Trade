import React from "react";
import { ArrowUpRight, ArrowDownRight, Minus } from "lucide-react";
import {
  formatPrice,
  type Broker,
  type MarketDiagnostic,
} from "../types/market";

interface CombinedFeedProps {
  diagnostics: MarketDiagnostic[];
  onFocusAsset: (broker: Broker, symbol: string) => void;
}

export const CombinedFeed: React.FC<CombinedFeedProps> = ({
  diagnostics,
  onFocusAsset,
}) => {
  if (!diagnostics.length) {
    return null;
  }

  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">
        Radar Multi-Bróker
      </span>
      <div className="flex flex-col gap-1 max-h-32 overflow-y-auto pr-0.5">
        {diagnostics.map((d) => {
          const isBuy = d.actionable && d.direction === "BUY";
          const isSell = d.actionable && d.direction === "SELL";
          return (
            <button
              key={`${d.broker}-${d.symbol}-${d.timeframe}`}
              type="button"
              onClick={() => onFocusAsset(d.broker, d.symbol)}
              className="hud-panel flex items-center justify-between rounded-lg px-2.5 py-1.5 text-left transition-colors hover:border-slate-500/60"
            >
              <div className="flex items-center gap-2 min-w-0">
                <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[9px] font-bold tracking-wider text-slate-300">
                  {d.broker === "IQOPTION" ? "IQ" : "BN"}
                </span>
                <span className="font-mono text-xs font-semibold text-slate-100 truncate">
                  {d.symbol}
                </span>
              </div>

              <div className="flex items-center gap-2.5 shrink-0">
                <span className="font-mono text-[11px] tabular-nums text-slate-400">
                  {formatPrice(d.price, d.broker)}
                </span>
                <span
                  className={`flex items-center gap-0.5 font-mono text-xs font-bold tabular-nums ${
                    isBuy
                      ? "text-[#00E676]"
                      : isSell
                        ? "text-[#FF4D6A]"
                        : "text-slate-400"
                  }`}
                >
                  {isBuy ? (
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  ) : isSell ? (
                    <ArrowDownRight className="h-3.5 w-3.5" />
                  ) : (
                    <Minus className="h-3 w-3" />
                  )}
                  {d.confidence_score}
                </span>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
};
