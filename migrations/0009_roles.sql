-- Roles are consumer-defined names, stored as a JSON array and copied into
-- access tokens at issuance. An empty array preserves existing behavior.
ALTER TABLE users
  ADD COLUMN roles TEXT NOT NULL DEFAULT '[]'
  CHECK (json_valid(roles) AND json_type(roles) = 'array');
