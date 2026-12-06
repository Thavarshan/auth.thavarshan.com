-- Add the admin flag and protect permanent admins from removal or demotion.

ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0
  CHECK (is_admin IN (0, 1));

CREATE INDEX idx_users_is_admin ON users (is_admin);

CREATE TRIGGER users_protect_admin_delete BEFORE DELETE ON users WHEN OLD.is_admin = 1 BEGIN SELECT RAISE(ABORT, 'Cannot delete an admin user'); END;

CREATE TRIGGER users_protect_admin_update BEFORE UPDATE OF is_active, is_admin ON users WHEN OLD.is_admin = 1 AND (NEW.is_active = 0 OR NEW.is_admin = 0) BEGIN SELECT RAISE(ABORT, 'Cannot deactivate or demote an admin user'); END;
