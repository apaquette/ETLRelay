-- Run this script separately against each disposable source/target database.
-- Source database: creates deterministic input rows.
CREATE TABLE IF NOT EXISTS etlrelay_source_records (
    id BIGINT PRIMARY KEY,
    amount BIGINT NOT NULL,
    state TEXT NOT NULL
);

INSERT INTO etlrelay_source_records (id, amount, state)
VALUES
    (1, 180, 'ready'),
    (2, -20, 'skip'),
    (3, 270, 'ready')
ON CONFLICT (id) DO UPDATE
SET amount = EXCLUDED.amount,
    state = EXCLUDED.state;

-- Destination database: creates an append-only demonstration target.
CREATE TABLE IF NOT EXISTS etlrelay_target_records (
    record_id BIGINT NOT NULL,
    amount BIGINT NOT NULL
);
