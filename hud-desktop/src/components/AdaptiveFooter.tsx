import React, { useState } from "react";
import { Check, Copy, RefreshCw, Timer } from "lucide-react";
import { formatPrice, type Broker, type MarketDiagnostic, type Timeframe } from "../types/market";

interface AdaptiveFooterProps {
  broker: Broker;
  timeframe: Timeframe;
  diagnostic: MarketDiagnostic | null;
  onScanNow: () => void;
  scanning: boolean;
}

export const AdaptiveFooter: React.FC<AdaptiveFooterProps> = ({
  broker,
  timeframe,
  diagnostic,
  onScanNow,
  scanning,
}) => {
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const handleCopy = async (key: string, value: number | null | undefined) => {
    if (value === null || value === undefined) return;
    const formatted = formatPrice(value, broker);
    try {
      await navigator.clipboard.writeText(formatted);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((prev) => (prev === key ? null : prev));
      }, 1300);
    } catch {
      // Clipboard unavailable
    }
  };

  const entryDisplay = diagnostic?.entry_price ?? diagnostic?.price ?? null;
  const expirationMinutes = diagnostic?.expiration_minutes ?? (timeframe === "1m" ? 1 : 5);

  return (
    <footer className="flex flex-col gap-2.5">
      {broker === "IQOPTION" ? (
        <div className="grid grid-cols-2 gap-2">
          <div className="hud-panel rounded-lg px-3 py-2">
            <span className="block text-[9px] font-semibold uppercase tracking-[0.12em] text-slate-400">
              Precio Entrada
            </span>
            <span className="font-mono text-sm font-bold tabular-nums text-slate-100">
              {formatPrice(entryDisplay, "IQOPTION")}
            </span>
          </div>

          <div className="hud-panel flex items-center justify-between rounded-lg px-3 py-2">
            <div>
              <span className="block text-[9px] font-semibold uppercase tracking-[0.12em] text-slate-400">
                Expiración
              </span>
              <span className="font-mono text-sm font-bold text-slate-100">
                {expirationMinutes} MIN
              </span>
            </div>
            <Timer className="h-4 w-4 text-slate-500" />
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-3 gap-1.5">
          {[
            {
              key: "entry",
              label: "Entrada",
              value: entryDisplay,
              valueColor: "text-slate-100",
            },
            {
              key: "sl",
              label: "Stop Loss",
              value: diagnostic?.stop_loss,
              valueColor: "text-[#FF4D6A]",
            },
            {
              key: "tp",
              label: "Take Profit",
              value: diagnostic?.take_profit,
              valueColor: "text-[#00E676]",
            },
          ].map((item) => {
            const isCopied = copiedKey === item.key;
            const clickable = item.value !== null && item.value !== undefined;
            return (
              <button
                key={item.key}
                type="button"
                disabled={!clickable}
                onClick={() => void handleCopy(item.key, item.value)}
                title={clickable ? `Copiar ${item.label}` : "Esperando señal"}
                className="hud-panel group flex flex-col items-start rounded-lg px-2.5 py-2 text-left transition-colors hover:border-slate-500/60 disabled:cursor-default disabled:opacity-65"
              >
                <div className="flex w-full items-center justify-between gap-1">
                  <span className="text-[9px] font-semibold uppercase tracking-[0.08em] text-slate-400">
                    {isCopied ? "Copiado" : item.label}
                  </span>
                  {clickable &&
                    (isCopied ? (
                      <Check className="h-2.5 w-2.5 text-[#00E676]" />
                    ) : (
                      <Copy className="h-2.5 w-2.5 text-slate-500 opacity-60 group-hover:opacity-100" />
                    ))}
                </div>
                <span
                  className={`mt-0.5 font-mono text-xs font-bold tabular-nums ${item.valueColor}`}
                >
                  {formatPrice(item.value, "BINANCE")}
                </span>
              </button>
            );
          })}
        </div>
      )}

      <button
        id="hud-scan-now"
        type="button"
        onClick={onScanNow}
        className="flex w-full items-center justify-center gap-2 rounded-lg bg-slate-100 py-2.5 text-xs font-bold uppercase tracking-[0.12em] text-[#0B0F19] transition-all hover:bg-white active:scale-[0.99]"
      >
        <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
        <span>ESCANEAR AHORA</span>
      </button>
    </footer>
  );
};
