-- Per-user access-token version for immediate revocation.
--
-- Access tokens carry the version in a `ver` claim. Bumping the
-- version (logout-all in the application, deactivation via the
-- trigger below) invalidates every outstanding access token on its
-- next check, instead of at expiry. Tokens issued before this
-- migration have no `ver` claim and read as version 0.

ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0;

CREATE TRIGGER users_bump_token_version_on_deactivate
AFTER UPDATE OF is_active ON users
WHEN OLD.is_active = 1 AND NEW.is_active = 0
BEGIN
  UPDATE users SET token_version = token_version + 1 WHERE id = NEW.id;
END;
