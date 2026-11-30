import type { Direction, MarketDiagnostic } from "../types/market";

type AlertTier = "pre" | "high";

export interface SoundTriggerResult {
  tier: AlertTier | null;
  flashDirection: "BUY" | "SELL" | null;
}

/**
 * Native Web Audio API synthesizer (zero external audio files).
 * - Pre-alert (75 - 79): single soft 520 Hz sine pulse.
 * - High Confluence (>= 80 & <= 10s left): clean ascending double ping (660 Hz -> 880 Hz).
 * Enforces anti-spam cooldown (at most one alert per candle tier, preventing repeated chimes).
 */
export class HudSoundEngine {
  private ctx: AudioContext | null = null;
  private firedCandles = new Map<string, AlertTier>();

  private ensureContext(): AudioContext | null {
    if (typeof window === "undefined") return null;
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return null;

    if (!this.ctx) {
      this.ctx = new AudioCtx();
    }
    if (this.ctx.state === "suspended") {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  public unlock(): void {
    this.ensureContext();
  }

  public playPreAlert(): void {
    const ctx = this.ensureContext();
    if (!ctx) return;

    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();

    osc.type = "sine";
    osc.frequency.setValueAtTime(520, now);

    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(0.11, now + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.16);

    osc.connect(gain);
    gain.connect(ctx.destination);

    osc.start(now);
    osc.stop(now + 0.18);
  }

  public playHighConfluenceAlert(): void {
    const ctx = this.ensureContext();
    if (!ctx) return;

    const now = ctx.currentTime;
    this.schedulePing(ctx, 660, now, 0.14, 0.16);
    this.schedulePing(ctx, 880, now + 0.125, 0.22, 0.18);
  }

  private schedulePing(
    ctx: AudioContext,
    frequency: number,
    startTime: number,
    duration: number,
    peakGain: number
  ): void {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();

    osc.type = "sine";
    osc.frequency.setValueAtTime(frequency, startTime);

    gain.gain.setValueAtTime(0.0001, startTime);
    gain.gain.linearRampToValueAtTime(peakGain, startTime + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);

    osc.connect(gain);
    gain.connect(ctx.destination);

    osc.start(startTime);
    osc.stop(startTime + duration + 0.02);
  }

  public evaluate(diagnostic: MarketDiagnostic | null, muted: boolean): SoundTriggerResult {
    if (!diagnostic || diagnostic.stream_state !== "LIVE" || !diagnostic.candle_open_time) {
      return { tier: null, flashDirection: null };
    }

    const score = diagnostic.confidence_score;
    const secsLeft = diagnostic.seconds_remaining;
    const dir: Direction = diagnostic.direction;
    if (dir === "NEUTRAL" || score < 75) {
      return { tier: null, flashDirection: null };
    }

    const candleKey = `${diagnostic.broker}:${diagnostic.symbol}:${diagnostic.timeframe}:${diagnostic.candle_open_time}`;
    const alreadyFired = this.firedCandles.get(candleKey);

    // Keep map bounded
    if (this.firedCandles.size > 200) {
      const oldestKey = this.firedCandles.keys().next().value;
      if (oldestKey) this.firedCandles.delete(oldestKey);
    }

    // High confluence alert: score >= 80 AND <= 10 seconds before candle close
    if (score >= 80 && secsLeft <= 10) {
      if (alreadyFired === "high") {
        return { tier: null, flashDirection: null };
      }
      this.firedCandles.set(candleKey, "high");
      if (!muted) {
        this.playHighConfluenceAlert();
      }
      return { tier: "high", flashDirection: dir };
    }

    // Pre-alert: score in 75..79 (preparing entry), strictly once per candle
    if (score >= 75 && score <= 79 && !alreadyFired) {
      this.firedCandles.set(candleKey, "pre");
      if (!muted) {
        this.playPreAlert();
      }
      return { tier: "pre", flashDirection: null };
    }

    return { tier: null, flashDirection: null };
  }
}

export const soundEngine = new HudSoundEngine();
