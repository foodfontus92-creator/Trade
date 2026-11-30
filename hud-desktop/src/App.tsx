import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { TopBar } from "./components/TopBar";
import { ScannerPanel } from "./components/ScannerPanel";
import { AdaptiveFooter } from "./components/AdaptiveFooter";
import { CombinedFeed } from "./components/CombinedFeed";
import { soundEngine } from "./services/soundEngine";
import { HudWebSocketClient, type ConnectionStatus } from "./services/wsClient";
import {
  closeHudWindow,
  minimizeHudWindow,
  toggleAlwaysOnTop,
} from "./services/tauriWindow";
import type {
  Broker,
  BrokerFilter,
  BrokerMetrics,
  HudUpdateMessage,
  Timeframe,
} from "./types/market";

const FALLBACK_SYMBOLS: Record<Broker, string[]> = {
  BINANCE: ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"],
  IQOPTION: ["EURUSD", "EURUSD-OTC", "GBPUSD", "GBPUSD-OTC", "USDJPY-OTC"],
};

const EMPTY_METRICS: BrokerMetrics = {
  broker: "BINANCE",
  wins: 0,
  losses: 0,
  pending: 0,
  total_resolved: 0,
  win_rate: 0,
};

export const App: React.FC = () => {
  const [selectedBroker, setSelectedBroker] = useState<BrokerFilter>("BINANCE");
  const [selectedSymbol, setSelectedSymbol] = useState<string>("BTCUSDT");
  const [timeframe, setTimeframe] = useState<Timeframe>("1m");
  const [muted, setMuted] = useState<boolean>(false);
  const [alwaysOnTop, setAlwaysOnTop] = useState<boolean>(true);
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>("CONNECTING");
  const [hudData, setHudData] = useState<HudUpdateMessage | null>(null);
  const [scanning, setScanning] = useState<boolean>(false);
  const [flashClass, setFlashClass] = useState<string>("");

  const mutedRef = useRef(muted);
  mutedRef.current = muted;

  const clientRef = useRef<HudWebSocketClient | null>(null);
  const flashTimerRef = useRef<number | null>(null);

  const triggerBorderFlash = useCallback((direction: "BUY" | "SELL") => {
    if (flashTimerRef.current !== null) {
      window.clearTimeout(flashTimerRef.current);
    }
    setFlashClass("");
    window.requestAnimationFrame(() => {
      setFlashClass(direction === "BUY" ? "hud-flash-buy" : "hud-flash-sell");
    });
    flashTimerRef.current = window.setTimeout(() => {
      setFlashClass("");
      flashTimerRef.current = null;
    }, 1450);
  }, []);

  useEffect(() => {
    const client = new HudWebSocketClient(
      (msg) => {
        setHudData(msg);
        const result = soundEngine.evaluate(msg.active_diagnostic, mutedRef.current);
        if (result.flashDirection) {
          triggerBorderFlash(result.flashDirection);
        }
      },
      (status) => setConnectionStatus(status)
    );
    clientRef.current = client;
    client.connect();

    return () => {
      client.disconnect();
      if (flashTimerRef.current !== null) {
        window.clearTimeout(flashTimerRef.current);
      }
    };
  }, [triggerBorderFlash]);

  const sendSubscription = useCallback(
    (broker: BrokerFilter, symbol: string, tf: Timeframe) => {
      clientRef.current?.send({
        action: "subscribe",
        broker,
        symbol,
        timeframe: tf,
      });
    },
    []
  );

  const symbolsForBroker = useMemo(() => {
    const map = hudData?.available_symbols;
    const brokerKey: Broker = selectedBroker === "IQOPTION" ? "IQOPTION" : "BINANCE";
    const remote = map?.[brokerKey];
    return remote && remote.length > 0 ? remote : FALLBACK_SYMBOLS[brokerKey];
  }, [hudData, selectedBroker]);

  const handleSelectBroker = (broker: BrokerFilter) => {
    soundEngine.unlock();
    setSelectedBroker(broker);
    let nextSymbol = selectedSymbol;
    if (broker !== "ALL") {
      const list =
        hudData?.available_symbols?.[broker] && hudData.available_symbols[broker].length > 0
          ? hudData.available_symbols[broker]
          : FALLBACK_SYMBOLS[broker];
      if (!list.includes(nextSymbol)) {
        nextSymbol = list[0];
        setSelectedSymbol(nextSymbol);
      }
    }
    sendSubscription(broker, nextSymbol, timeframe);
  };

  const handleSelectSymbol = (symbol: string) => {
    soundEngine.unlock();
    setSelectedSymbol(symbol);
    sendSubscription(selectedBroker, symbol, timeframe);
  };

  const handleSelectTimeframe = (tf: Timeframe) => {
    soundEngine.unlock();
    setTimeframe(tf);
    sendSubscription(selectedBroker, selectedSymbol, tf);
  };

  const handleScanNow = () => {
    soundEngine.unlock();
    setScanning(true);
    clientRef.current?.send({
      action: "scan_now",
      broker: selectedBroker,
      symbol: selectedSymbol,
      timeframe,
    });
    window.setTimeout(() => setScanning(false), 600);
  };

  const handleToggleMute = () => {
    soundEngine.unlock();
    setMuted((prev) => !prev);
  };

  const handleToggleAlwaysOnTop = async () => {
    const next = !alwaysOnTop;
    const applied = await toggleAlwaysOnTop(next);
    setAlwaysOnTop(applied);
  };

  const handleFocusAsset = (broker: Broker, symbol: string) => {
    soundEngine.unlock();
    setSelectedBroker(broker);
    setSelectedSymbol(symbol);
    sendSubscription(broker, symbol, timeframe);
  };

  const activeDiagnostic = hudData?.active_diagnostic ?? null;
  const activeMetrics: BrokerMetrics =
    hudData?.metrics?.[selectedBroker] ?? { ...EMPTY_METRICS, broker: selectedBroker };
  const footerBroker: Broker =
    selectedBroker === "ALL"
      ? (activeDiagnostic?.broker ?? "BINANCE")
      : selectedBroker;

  return (
    <main className="h-full w-full p-1">
      <div
        className={`hud-shell flex h-full w-full flex-col justify-between gap-3 rounded-2xl p-3.5 ${flashClass}`}
      >
        <TopBar
          selectedBroker={selectedBroker}
          onSelectBroker={handleSelectBroker}
          symbols={symbolsForBroker}
          selectedSymbol={selectedSymbol}
          onSelectSymbol={handleSelectSymbol}
          timeframe={timeframe}
          onSelectTimeframe={handleSelectTimeframe}
          metrics={activeMetrics}
          muted={muted}
          onToggleMute={handleToggleMute}
          alwaysOnTop={alwaysOnTop}
          onToggleAlwaysOnTop={() => void handleToggleAlwaysOnTop()}
          onMinimize={() => void minimizeHudWindow()}
          onClose={() => void closeHudWindow()}
          connectionStatus={connectionStatus}
          streamState={activeDiagnostic?.stream_state}
        />

        <div className="flex flex-1 flex-col justify-center gap-2.5 overflow-y-auto">
          <ScannerPanel diagnostic={activeDiagnostic} />
          {selectedBroker === "ALL" && (
            <CombinedFeed
              diagnostics={hudData?.combined_diagnostics ?? []}
              onFocusAsset={handleFocusAsset}
            />
          )}
        </div>

        <AdaptiveFooter
          broker={footerBroker}
          timeframe={timeframe}
          diagnostic={activeDiagnostic}
          onScanNow={handleScanNow}
          scanning={scanning}
        />
      </div>
    </main>
  );
};

export default App;
