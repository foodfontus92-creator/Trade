export type Broker = "BINANCE" | "IQOPTION";
export type BrokerFilter = "BINANCE" | "IQOPTION" | "ALL";
export type Timeframe = "1m" | "5m";
export type Direction = "BUY" | "SELL" | "NEUTRAL";
export type SignalQuality = "ALTA" | "MEDIA" | "BAJA";
export type SignalStatus = "PENDING" | "WIN" | "LOSS";
export type StreamState = "LIVE" | "CONNECTING" | "AWAITING_AUTH" | "OFFLINE";

export interface BrokerMetrics {
  broker: BrokerFilter;
  wins: number;
  losses: number;
  pending: number;
  total_resolved: number;
  win_rate: number;
}

export interface MarketDiagnostic {
  broker: Broker;
  symbol: string;
  timeframe: Timeframe;
  stream_state: StreamState;
  status_label: string;
  price: number | null;
  candle_open_time: string | null;
  seconds_remaining: number;
  candle_duration_seconds: number;
  confidence_score: number;
  direction: Direction;
  signal_quality: SignalQuality;
  pattern_reason: string;
  actionable: boolean;
  entry_price: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  expiration_minutes: number | null;
  rsi_value: number | null;
  rvol_value: number | null;
  ema9: number | null;
  ema21: number | null;
  ema50: number | null;
  vwap: number | null;
  atr14: number | null;
  ema_trend: "ALCISTA" | "BAJISTA" | "LATERAL" | null;
  updated_at: string;
}

export interface SignalRecord {
  id: number;
  broker: Broker;
  symbol: string;
  timeframe: Timeframe;
  direction: "BUY" | "SELL";
  expiration_minutes: number | null;
  confidence_score: number;
  pattern_reason: string;
  entry_price: number;
  stop_loss: number | null;
  take_profit: number | null;
  rsi_value: number;
  rvol_value: number;
  status: SignalStatus;
  candle_open_time: string;
  expires_at: string | null;
  resolved_price: number | null;
  resolved_at: string | null;
  created_at: string;
}

export interface HudUpdateMessage {
  type: "market_update" | "pong" | "error";
  selected_broker: BrokerFilter;
  active_diagnostic: MarketDiagnostic | null;
  combined_diagnostics: MarketDiagnostic[];
  metrics: Record<string, BrokerMetrics>;
  recent_signals: SignalRecord[];
  available_symbols: Record<string, string[]>;
  server_time: string;
}

export interface HudClientCommand {
  action: "subscribe" | "scan_now" | "ping";
  broker?: BrokerFilter;
  symbol?: string;
  timeframe?: Timeframe;
}

export function formatPrice(price: number | null | undefined, broker?: Broker): string {
  if (price === null || price === undefined || Number.isNaN(price)) {
    return "—";
  }
  if (broker === "IQOPTION") {
    return price >= 50 ? price.toFixed(3) : price.toFixed(5);
  }
  if (price >= 1000) return price.toFixed(2);
  if (price >= 10) return price.toFixed(3);
  if (price >= 1) return price.toFixed(4);
  return price.toFixed(6);
}

export function formatCountdown(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}s`;
}
