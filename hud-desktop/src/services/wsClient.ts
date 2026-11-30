import type { HudClientCommand, HudUpdateMessage } from "../types/market";

export type ConnectionStatus = "CONNECTED" | "CONNECTING" | "DISCONNECTED";

const DEFAULT_WS_URL =
  (import.meta.env.VITE_HUD_WS_URL as string | undefined) || "ws://127.0.0.1:8000/ws/hud";

export class HudWebSocketClient {
  private ws: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private backoffMs = 1000;
  private closedManually = false;
  private lastSubscription: HudClientCommand | null = null;

  private readonly onMessage: (msg: HudUpdateMessage) => void;
  private readonly onStatusChange: (status: ConnectionStatus) => void;

  constructor(
    onMessage: (msg: HudUpdateMessage) => void,
    onStatusChange: (status: ConnectionStatus) => void
  ) {
    this.onMessage = onMessage;
    this.onStatusChange = onStatusChange;
  }

  public connect(): void {
    this.closedManually = false;
    this.openSocket();
  }

  public disconnect(): void {
    this.closedManually = true;
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.onStatusChange("DISCONNECTED");
  }

  public send(cmd: HudClientCommand): void {
    if (cmd.action === "subscribe") {
      this.lastSubscription = cmd;
    }
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(cmd));
    }
  }

  private openSocket(): void {
    if (this.closedManually) return;
    this.onStatusChange("CONNECTING");

    try {
      const ws = new WebSocket(DEFAULT_WS_URL);
      this.ws = ws;

      ws.onopen = () => {
        this.backoffMs = 1000;
        this.onStatusChange("CONNECTED");
        if (this.lastSubscription) {
          ws.send(JSON.stringify(this.lastSubscription));
        }
      };

      ws.onmessage = (event: MessageEvent<string>) => {
        try {
          const parsed = JSON.parse(event.data) as HudUpdateMessage;
          if (parsed.type === "market_update") {
            this.onMessage(parsed);
          }
        } catch {
          // Ignore non-JSON frames
        }
      };

      ws.onclose = () => {
        this.ws = null;
        if (!this.closedManually) {
          this.onStatusChange("DISCONNECTED");
          this.scheduleReconnect();
        }
      };

      ws.onerror = () => {
        ws.close();
      };
    } catch {
      this.onStatusChange("DISCONNECTED");
      this.scheduleReconnect();
    }
  }

  private scheduleReconnect(): void {
    if (this.closedManually || this.reconnectTimer !== null) return;
    const delay = this.backoffMs;
    this.backoffMs = Math.min(this.backoffMs * 1.8, 12000);
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.openSocket();
    }, delay);
  }
}
