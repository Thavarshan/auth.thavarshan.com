-- Keep the daily dead-letter retention query bounded as the outbox grows.
CREATE INDEX idx_webhook_deliveries_dead_updated
  ON webhook_deliveries (updated_at)
  WHERE status = 'dead';

CREATE INDEX idx_invitations_used_at
  ON invitations (used_at)
  WHERE used_at IS NOT NULL;
