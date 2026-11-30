-- ==============================================================================
-- Trading HUD - PostgreSQL 16 Schema Initialization
-- ==============================================================================

CREATE TABLE IF NOT EXISTS signals (
    id BIGSERIAL PRIMARY KEY,
    broker VARCHAR(16) NOT NULL CHECK (broker IN ('BINANCE', 'IQOPTION')),
    symbol VARCHAR(32) NOT NULL,
    timeframe VARCHAR(8) NOT NULL CHECK (timeframe IN ('1m', '5m')),
    direction VARCHAR(8) NOT NULL CHECK (direction IN ('BUY', 'SELL')),
    expiration_minutes SMALLINT NULL CHECK (expiration_minutes IN (1, 5)),
    confidence_score SMALLINT NOT NULL CHECK (confidence_score >= 0 AND confidence_score <= 100),
    pattern_reason TEXT NOT NULL,
    entry_price NUMERIC(20, 8) NOT NULL CHECK (entry_price > 0),
    stop_loss NUMERIC(20, 8) NULL CHECK (stop_loss IS NULL OR stop_loss > 0),
    take_profit NUMERIC(20, 8) NULL CHECK (take_profit IS NULL OR take_profit > 0),
    rsi_value NUMERIC(8, 4) NOT NULL,
    rvol_value NUMERIC(10, 4) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'WIN', 'LOSS')),
    candle_open_time TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ NULL,
    resolved_price NUMERIC(20, 8) NULL,
    resolved_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Domain consistency constraints
    CONSTRAINT chk_binance_levels CHECK (
        broker <> 'BINANCE' OR (stop_loss IS NOT NULL AND take_profit IS NOT NULL AND expiration_minutes IS NULL)
    ),
    CONSTRAINT chk_iqoption_expiration CHECK (
        broker <> 'IQOPTION' OR (expiration_minutes IN (1, 5) AND expires_at IS NOT NULL)
    ),
    CONSTRAINT uq_signal_per_candle UNIQUE (broker, symbol, timeframe, candle_open_time)
);

CREATE INDEX IF NOT EXISTS idx_signals_broker_status
    ON signals (broker, status);

CREATE INDEX IF NOT EXISTS idx_signals_pending_lookup
    ON signals (status, broker, symbol)
    WHERE status = 'PENDING';

CREATE INDEX IF NOT EXISTS idx_signals_created_at_desc
    ON signals (created_at DESC);

-- Real-time aggregated audit metrics filterable by broker ('BINANCE', 'IQOPTION', or 'ALL')
CREATE OR REPLACE VIEW broker_metrics AS
WITH brokers(broker) AS (
    VALUES ('BINANCE'::VARCHAR(16)), ('IQOPTION'::VARCHAR(16))
),
per_broker AS (
    SELECT
        b.broker,
        COALESCE(COUNT(*) FILTER (WHERE s.status = 'WIN'), 0)::BIGINT AS wins,
        COALESCE(COUNT(*) FILTER (WHERE s.status = 'LOSS'), 0)::BIGINT AS losses,
        COALESCE(COUNT(*) FILTER (WHERE s.status = 'PENDING'), 0)::BIGINT AS pending,
        COALESCE(COUNT(*) FILTER (WHERE s.status IN ('WIN', 'LOSS')), 0)::BIGINT AS total_resolved,
        CASE
            WHEN COUNT(*) FILTER (WHERE s.status IN ('WIN', 'LOSS')) = 0 THEN 0.00::NUMERIC(6, 2)
            ELSE ROUND(
                (COUNT(*) FILTER (WHERE s.status = 'WIN')::NUMERIC * 100.0)
                / COUNT(*) FILTER (WHERE s.status IN ('WIN', 'LOSS'))::NUMERIC,
                2
            )
        END AS win_rate
    FROM brokers b
    LEFT JOIN signals s ON s.broker = b.broker
    GROUP BY b.broker
)
SELECT
    broker,
    wins,
    losses,
    pending,
    total_resolved,
    win_rate
FROM per_broker
UNION ALL
SELECT
    'ALL'::VARCHAR(16) AS broker,
    COALESCE(SUM(wins), 0)::BIGINT AS wins,
    COALESCE(SUM(losses), 0)::BIGINT AS losses,
    COALESCE(SUM(pending), 0)::BIGINT AS pending,
    COALESCE(SUM(total_resolved), 0)::BIGINT AS total_resolved,
    CASE
        WHEN COALESCE(SUM(total_resolved), 0) = 0 THEN 0.00::NUMERIC(6, 2)
        ELSE ROUND((SUM(wins)::NUMERIC * 100.0) / SUM(total_resolved)::NUMERIC, 2)
    END AS win_rate
FROM per_broker;
