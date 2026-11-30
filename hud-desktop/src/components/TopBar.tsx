import React from "react";
import {
  Minus,
  Pin,
  PinOff,
  Volume2,
  VolumeX,
  X,
  ChevronDown,
  Activity,
} from "lucide-react";
import type { BrokerFilter, BrokerMetrics, StreamState, Timeframe } from "../types/market";
import type { ConnectionStatus } from "../services/wsClient";

interface TopBarProps {
  selectedBroker: BrokerFilter;
  onSelectBroker: (broker: BrokerFilter) => void;
  symbols: string[];
  selectedSymbol: string;
  onSelectSymbol: (symbol: string) => void;
  timeframe: Timeframe;
  onSelectTimeframe: (tf: Timeframe) => void;
  metrics: BrokerMetrics;
  muted: boolean;
  onToggleMute: () => void;
  alwaysOnTop: boolean;
  onToggleAlwaysOnTop: () => void;
  onMinimize: () => void;
  onClose: () => void;
  connectionStatus: ConnectionStatus;
  streamState?: StreamState;
}

const BROKER_TABS: { id: BrokerFilter; label: string }[] = [
  { id: "IQOPTION", label: "IQ OPTION" },
  { id: "BINANCE", label: "BINANCE" },
  { id: "ALL", label: "TODOS" },
];

export const TopBar: React.FC<TopBarProps> = ({
  selectedBroker,
  onSelectBroker,
  symbols,
  selectedSymbol,
  onSelectSymbol,
  timeframe,
  onSelectTimeframe,
  metrics,
  muted,
  onToggleMute,
  alwaysOnTop,
  onToggleAlwaysOnTop,
  onMinimize,
  onClose,
  connectionStatus,
  streamState,
}) => {
  const isLive = connectionStatus === "CONNECTED" && streamState === "LIVE";
  const dotColor = isLive
    ? "bg-[#00E676]"
    : connectionStatus === "CONNECTED"
      ? "bg-amber-400"
      : "bg-slate-500";
  const statusText =
    connectionStatus !== "CONNECTED"
      ? "Reconectando"
      : streamState === "LIVE"
        ? "En Vivo"
        : streamState === "AWAITING_AUTH"
          ? "Sin Sesión"
          : "Sincronizando";

  return (
    <header className="flex flex-col gap-2.5 select-none">
      {/* Draggable Title & Window Controls */}
      <div
        data-tauri-drag-region
        className="flex items-center justify-between cursor-grab active:cursor-grabbing"
      >
        <div data-tauri-drag-region className="flex items-center gap-2">
          <span className={`inline-block h-2 w-2 rounded-full ${dotColor}`} />
          <span
            data-tauri-drag-region
            className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-300"
          >
            Escáner Intradía
          </span>
          <span className="text-[10px] font-medium text-slate-500">· {statusText}</span>
        </div>

        <div className="flex items-center gap-1">
          <button
            id="hud-audio-toggle"
            type="button"
            onClick={onToggleMute}
            title={muted ? "Activar alertas sonoras" : "Silenciar alertas sonoras"}
            aria-label={muted ? "Activar alertas sonoras" : "Silenciar alertas sonoras"}
            className={`flex h-6 w-6 items-center justify-center rounded-md transition-colors ${
              muted
                ? "bg-slate-800/70 text-slate-500 hover:text-slate-300"
                : "bg-emerald-500/15 text-[#00E676] hover:bg-emerald-500/25"
            }`}
          >
            {muted ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
          </button>

          <button
            id="hud-pin-toggle"
            type="button"
            onClick={onToggleAlwaysOnTop}
            title={alwaysOnTop ? "Ventana siempre visible activa" : "Fijar ventana arriba"}
            aria-label="Fijar ventana siempre arriba"
            className={`flex h-6 w-6 items-center justify-center rounded-md transition-colors ${
              alwaysOnTop
                ? "bg-slate-700/70 text-slate-200 hover:bg-slate-700"
                : "text-slate-500 hover:bg-slate-800/70 hover:text-slate-300"
            }`}
          >
            {alwaysOnTop ? <Pin className="h-3 w-3" /> : <PinOff className="h-3 w-3" />}
          </button>

          <button
            id="hud-minimize"
            type="button"
            onClick={onMinimize}
            title="Minimizar"
            aria-label="Minimizar ventana"
            className="flex h-6 w-6 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-800/80 hover:text-slate-200"
          >
            <Minus className="h-3.5 w-3.5" />
          </button>

          <button
            id="hud-close"
            type="button"
            onClick={onClose}
            title="Cerrar"
            aria-label="Cerrar ventana"
            className="flex h-6 w-6 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-rose-500/20 hover:text-[#FF4D6A]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Broker Mode Switcher */}
      <div className="grid grid-cols-3 gap-1 rounded-lg bg-slate-900/80 p-1 border border-slate-800/90">
        {BROKER_TABS.map((tab) => {
          const active = selectedBroker === tab.id;
          return (
            <button
              key={tab.id}
              id={`broker-tab-${tab.id.toLowerCase()}`}
              type="button"
              onClick={() => onSelectBroker(tab.id)}
              className={`rounded-md py-1.5 text-[11px] font-semibold tracking-[0.06em] transition-all ${
                active
                  ? "bg-slate-800 text-white shadow-sm ring-1 ring-slate-600/60"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Real-Time Audited Scoreboard */}
      <div className="hud-panel flex items-center justify-between rounded-lg px-3 py-2">
        <div className="flex items-center gap-3">
          <div className="flex items-baseline gap-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              WINS
            </span>
            <span className="font-mono text-sm font-bold tabular-nums text-[#00E676]">
              {metrics.wins}
            </span>
          </div>
          <span className="text-slate-700">|</span>
          <div className="flex items-baseline gap-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              LOSSES
            </span>
            <span className="font-mono text-sm font-bold tabular-nums text-[#FF4D6A]">
              {metrics.losses}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Activity className="h-3.5 w-3.5 text-slate-500" />
          <div className="flex items-baseline gap-1">
            <span className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Win Rate
            </span>
            <span
              className={`font-mono text-sm font-bold tabular-nums ${
                metrics.win_rate >= 60
                  ? "text-[#00E676]"
                  : metrics.total_resolved === 0
                    ? "text-slate-300"
                    : "text-amber-400"
              }`}
            >
              {metrics.win_rate.toFixed(1)}%
            </span>
          </div>
        </div>
      </div>

      {/* Dynamic Asset & Timeframe Controls */}
      <div className="flex items-center gap-2">
        {selectedBroker !== "ALL" ? (
          <div className="relative flex-1">
            <select
              id="hud-symbol-select"
              value={selectedSymbol}
              onChange={(e) => onSelectSymbol(e.target.value)}
              aria-label="Seleccionar activo"
              className="w-full appearance-none rounded-lg bg-slate-900/90 border border-slate-700/70 py-1.5 pl-3 pr-8 font-mono text-xs font-semibold text-slate-100 outline-none transition-colors focus:border-slate-500 cursor-pointer"
            >
              {symbols.map((sym) => (
                <option key={sym} value={sym} className="bg-[#0B0F19] text-slate-100">
                  {sym}
                </option>
              ))}
            </select>
            <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          </div>
        ) : (
          <div className="flex-1 rounded-lg bg-slate-900/60 border border-slate-800/80 px-3 py-1.5 text-[11px] font-medium text-slate-400">
            Vista Combinada · IQ Option + Binance
          </div>
        )}

        <div className="flex rounded-lg bg-slate-900/90 p-0.5 border border-slate-700/70">
          {(["1m", "5m"] as Timeframe[]).map((tf) => {
            const active = timeframe === tf;
            return (
              <button
                key={tf}
                id={`tf-${tf}`}
                type="button"
                onClick={() => onSelectTimeframe(tf)}
                className={`rounded-md px-2.5 py-1 font-mono text-xs font-semibold transition-all ${
                  active
                    ? "bg-slate-700 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {tf}
              </button>
            );
          })}
        </div>
      </div>
    </header>
  );
};
