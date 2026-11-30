from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

import asyncpg

from app.models import (
    Broker,
    BrokerFilter,
    BrokerMetrics,
    SignalCreate,
    SignalRecord,
    SignalStatus,
    Timeframe,
)

logger = logging.getLogger(__name__)


class Database:
    """Async PostgreSQL 16 repository with parameterized queries and connection pooling."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._pool: Optional[asyncpg.Pool] = None

    @property
    def is_connected(self) -> bool:
        return self._pool is not None

    async def connect(self, retries: int = 12, delay_seconds: float = 2.0) -> None:
        last_error: Optional[Exception] = None
        for attempt in range(1, retries + 1):
            try:
                self._pool = await asyncpg.create_pool(
                    dsn=self._dsn,
                    min_size=2,
                    max_size=10,
                    command_timeout=15,
                )
                async with self._pool.acquire() as conn:
                    await conn.fetchval("SELECT 1")
                logger.info("PostgreSQL pool established")
                return
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Database connection attempt %d/%d failed; retrying in %.1fs",
                    attempt,
                    retries,
                    delay_seconds,
                )
                await asyncio.sleep(delay_seconds)
        raise RuntimeError(f"Unable to connect to PostgreSQL after {retries} attempts: {last_error}")

    async def disconnect(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
            logger.info("PostgreSQL pool closed")

    async def insert_signal(self, signal: SignalCreate) -> Optional[SignalRecord]:
        """Insert an audited signal idempotently (at most one signal per broker/symbol/timeframe/candle)."""
        if self._pool is None:
            return None

        query = """
            INSERT INTO signals (
                broker,
                symbol,
                timeframe,
                direction,
                expiration_minutes,
                confidence_score,
                pattern_reason,
                entry_price,
                stop_loss,
                take_profit,
                rsi_value,
                rvol_value,
                status,
                candle_open_time,
                expires_at
            )
            VALUES (
                $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, 'PENDING', $13, $14
            )
            ON CONFLICT (broker, symbol, timeframe, candle_open_time) DO NOTHING
            RETURNING
                id, broker, symbol, timeframe, direction, expiration_minutes,
                confidence_score, pattern_reason, entry_price, stop_loss, take_profit,
                rsi_value, rvol_value, status, candle_open_time, expires_at,
                resolved_price, resolved_at, created_at
        """
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                query,
                signal.broker.value,
                signal.symbol,
                signal.timeframe.value,
                signal.direction,
                signal.expiration_minutes,
                signal.confidence_score,
                signal.pattern_reason,
                signal.entry_price,
                signal.stop_loss,
                signal.take_profit,
                signal.rsi_value,
                signal.rvol_value,
                signal.candle_open_time,
                signal.expires_at,
            )
        return self._row_to_signal(row) if row is not None else None

    async def resolve_signal(
        self,
        signal_id: int,
        status: SignalStatus,
        resolved_price: float,
        resolved_at: Optional[datetime] = None,
    ) -> Optional[SignalRecord]:
        """Atomically resolve a PENDING signal to WIN or LOSS."""
        if self._pool is None or status not in (SignalStatus.WIN, SignalStatus.LOSS):
            return None

        ts = resolved_at or datetime.now(timezone.utc)
        query = """
            UPDATE signals
            SET status = $2,
                resolved_price = $3,
                resolved_at = $4
            WHERE id = $1 AND status = 'PENDING'
            RETURNING
                id, broker, symbol, timeframe, direction, expiration_minutes,
                confidence_score, pattern_reason, entry_price, stop_loss, take_profit,
                rsi_value, rvol_value, status, candle_open_time, expires_at,
                resolved_price, resolved_at, created_at
        """
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(query, signal_id, status.value, resolved_price, ts)
        return self._row_to_signal(row) if row is not None else None

    async def get_pending_signals(self) -> list[SignalRecord]:
        if self._pool is None:
            return []
        query = """
            SELECT
                id, broker, symbol, timeframe, direction, expiration_minutes,
                confidence_score, pattern_reason, entry_price, stop_loss, take_profit,
                rsi_value, rvol_value, status, candle_open_time, expires_at,
                resolved_price, resolved_at, created_at
            FROM signals
            WHERE status = 'PENDING'
            ORDER BY created_at ASC
        """
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(query)
        return [self._row_to_signal(r) for r in rows]

    async def get_recent_signals(
        self,
        broker: BrokerFilter = BrokerFilter.ALL,
        limit: int = 12,
    ) -> list[SignalRecord]:
        if self._pool is None:
            return []
        safe_limit = max(1, min(limit, 50))
        if broker == BrokerFilter.ALL:
            query = """
                SELECT
                    id, broker, symbol, timeframe, direction, expiration_minutes,
                    confidence_score, pattern_reason, entry_price, stop_loss, take_profit,
                    rsi_value, rvol_value, status, candle_open_time, expires_at,
                    resolved_price, resolved_at, created_at
                FROM signals
                ORDER BY created_at DESC
                LIMIT $1
            """
            params = (safe_limit,)
        else:
            query = """
                SELECT
                    id, broker, symbol, timeframe, direction, expiration_minutes,
                    confidence_score, pattern_reason, entry_price, stop_loss, take_profit,
                    rsi_value, rvol_value, status, candle_open_time, expires_at,
                    resolved_price, resolved_at, created_at
                FROM signals
                WHERE broker = $1
                ORDER BY created_at DESC
                LIMIT $2
            """
            params = (broker.value, safe_limit)

        async with self._pool.acquire() as conn:
            rows = await conn.fetch(query, *params)
        return [self._row_to_signal(r) for r in rows]

    async def get_all_broker_metrics(self) -> dict[str, BrokerMetrics]:
        default_map: dict[str, BrokerMetrics] = {
            BrokerFilter.BINANCE.value: BrokerMetrics(broker=BrokerFilter.BINANCE),
            BrokerFilter.IQOPTION.value: BrokerMetrics(broker=BrokerFilter.IQOPTION),
            BrokerFilter.ALL.value: BrokerMetrics(broker=BrokerFilter.ALL),
        }
        if self._pool is None:
            return default_map

        query = """
            SELECT broker, wins, losses, pending, total_resolved, win_rate
            FROM broker_metrics
        """
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(query)

        for row in rows:
            key = str(row["broker"])
            default_map[key] = BrokerMetrics(
                broker=BrokerFilter(key),
                wins=int(row["wins"]),
                losses=int(row["losses"]),
                pending=int(row["pending"]),
                total_resolved=int(row["total_resolved"]),
                win_rate=float(row["win_rate"]),
            )
        return default_map

    async def get_broker_metrics(self, broker: BrokerFilter) -> BrokerMetrics:
        metrics = await self.get_all_broker_metrics()
        return metrics.get(broker.value, BrokerMetrics(broker=broker))

    @staticmethod
    def _row_to_signal(row: asyncpg.Record) -> SignalRecord:
        return SignalRecord(
            id=int(row["id"]),
            broker=Broker(row["broker"]),
            symbol=str(row["symbol"]),
            timeframe=Timeframe(row["timeframe"]),
            direction=row["direction"],
            expiration_minutes=int(row["expiration_minutes"]) if row["expiration_minutes"] is not None else None,
            confidence_score=int(row["confidence_score"]),
            pattern_reason=str(row["pattern_reason"]),
            entry_price=float(row["entry_price"]),
            stop_loss=float(row["stop_loss"]) if row["stop_loss"] is not None else None,
            take_profit=float(row["take_profit"]) if row["take_profit"] is not None else None,
            rsi_value=float(row["rsi_value"]),
            rvol_value=float(row["rvol_value"]),
            status=SignalStatus(row["status"]),
            candle_open_time=row["candle_open_time"],
            expires_at=row["expires_at"],
            resolved_price=float(row["resolved_price"]) if row["resolved_price"] is not None else None,
            resolved_at=row["resolved_at"],
            created_at=row["created_at"],
        )
