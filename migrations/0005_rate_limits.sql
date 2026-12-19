-- Fixed-window rate-limit counters, shared across workers via D1.
--
-- One row per counter key (route + dimension + hashed IP/email).
-- `window_start` is the aligned start of the current fixed window;
-- increments upsert atomically and reset the count when the window
-- rolls over, so no read-modify-write race can exceed a limit.

CREATE TABLE rate_limit_counters (
  key TEXT PRIMARY KEY,
  window_start TEXT NOT NULL,
  count INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE INDEX idx_rate_limit_counters_window
  ON rate_limit_counters (window_start);
