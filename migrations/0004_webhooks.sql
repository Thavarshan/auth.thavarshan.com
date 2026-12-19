-- Persist outbound webhook deliveries (transactional outbox).
--
-- Lifecycle events are enqueued during the originating request and
-- delivered asynchronously by the scheduled handler, giving
-- at-least-once delivery with exponential-backoff retries. Rows are
-- kept after delivery/dead-lettering so delivery state stays visible
-- and queryable. `event_id` is the payload's id: consumers dedupe on
-- it, which makes redelivery after a crash safe.

CREATE TABLE webhook_deliveries (
  id TEXT PRIMARY KEY,
  event_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  url TEXT NOT NULL,
  payload TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'delivered', 'dead')),
  attempts INTEGER NOT NULL DEFAULT 0,
  next_attempt_at TEXT NOT NULL,
  last_error TEXT,
  delivered_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX idx_webhook_deliveries_due
  ON webhook_deliveries (status, next_attempt_at);
CREATE INDEX idx_webhook_deliveries_delivered
  ON webhook_deliveries (status, delivered_at);
CREATE INDEX idx_webhook_deliveries_event_id
  ON webhook_deliveries (event_id);
