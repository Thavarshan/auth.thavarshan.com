-- Add the optional public username (handle) to users and backfill it.
--
-- SQLite has no NFKD Unicode normalization or regex character stripping,
-- so the backfill approximates slugify_username() / username_base() in
-- src/auth_thavarshan_com/core/validation.py with a series of small
-- UPDATEs: fold accented letters to ASCII, turn separators into hyphens,
-- collapse hyphen runs, trim, apply the "user" fallback / minimum-length
-- padding, and cap at 30 characters. Two transient columns hold the
-- pre-dedupe slug (username_base) and the first suffix to try
-- (username_start: 2 for reserved handles, else 1) so dedupe passes do
-- not depend on values already rewritten.
--
-- Dedupe assigns, in created_at/id order, the plain slug first and then
-- "-2", "-3", ... suffixes, matching registration-time generation.
-- A suffix can still collide with another user's real slug (for example
-- "Ada Lovelace" duplicated produces ada-lovelace-2, which is also the
-- slug of "Ada Lovelace 2"), so four follow-up passes bump any remaining
-- later duplicates to their next suffix. Finally, a deterministic safety-net
-- pass appends a lowercase hex fragment derived from the user id to break
-- any hypothetical deeper clash chains before building the unique index.
--
-- Names whose slug still contains characters outside [a-z0-9-] after
-- folding (for example CJK, Cyrillic, or emoji-only names, which Python
-- would drop to an empty slug) take the same "user" fallback here, so
-- every backfilled username satisfies ^[a-z0-9]+(-[a-z0-9]+)*$ and the
-- 3-30 character rule. Mixed names such as "<CJK> Ada" fall back as a
-- whole in SQL where Python would keep the Latin part; the user can
-- simply PATCH a handle afterwards.

ALTER TABLE users ADD COLUMN username TEXT;
ALTER TABLE users ADD COLUMN username_base TEXT;
ALTER TABLE users ADD COLUMN username_start INTEGER;

UPDATE users SET username_base = trim(first_name || ' ' || last_name);

UPDATE users SET username_base = replace(username_base, 'À', 'a');
UPDATE users SET username_base = replace(username_base, 'Á', 'a');
UPDATE users SET username_base = replace(username_base, 'Â', 'a');
UPDATE users SET username_base = replace(username_base, 'Ã', 'a');
UPDATE users SET username_base = replace(username_base, 'Ä', 'a');
UPDATE users SET username_base = replace(username_base, 'Å', 'a');
UPDATE users SET username_base = replace(username_base, 'à', 'a');
UPDATE users SET username_base = replace(username_base, 'á', 'a');
UPDATE users SET username_base = replace(username_base, 'â', 'a');
UPDATE users SET username_base = replace(username_base, 'ã', 'a');
UPDATE users SET username_base = replace(username_base, 'ä', 'a');
UPDATE users SET username_base = replace(username_base, 'å', 'a');
UPDATE users SET username_base = replace(username_base, 'Æ', '');
UPDATE users SET username_base = replace(username_base, 'æ', '');
UPDATE users SET username_base = replace(username_base, 'Ą', 'a');
UPDATE users SET username_base = replace(username_base, 'ą', 'a');
UPDATE users SET username_base = replace(username_base, 'Ă', 'a');
UPDATE users SET username_base = replace(username_base, 'ă', 'a');
UPDATE users SET username_base = replace(username_base, 'Ç', 'c');
UPDATE users SET username_base = replace(username_base, 'ç', 'c');
UPDATE users SET username_base = replace(username_base, 'Ð', '');
UPDATE users SET username_base = replace(username_base, 'ð', '');
UPDATE users SET username_base = replace(username_base, 'Đ', '');
UPDATE users SET username_base = replace(username_base, 'đ', '');
UPDATE users SET username_base = replace(username_base, 'Ć', 'c');
UPDATE users SET username_base = replace(username_base, 'ć', 'c');
UPDATE users SET username_base = replace(username_base, 'È', 'e');
UPDATE users SET username_base = replace(username_base, 'É', 'e');
UPDATE users SET username_base = replace(username_base, 'Ê', 'e');
UPDATE users SET username_base = replace(username_base, 'Ë', 'e');
UPDATE users SET username_base = replace(username_base, 'è', 'e');
UPDATE users SET username_base = replace(username_base, 'é', 'e');
UPDATE users SET username_base = replace(username_base, 'ê', 'e');
UPDATE users SET username_base = replace(username_base, 'ë', 'e');
UPDATE users SET username_base = replace(username_base, 'Ğ', 'g');
UPDATE users SET username_base = replace(username_base, 'ğ', 'g');
UPDATE users SET username_base = replace(username_base, 'Ì', 'i');
UPDATE users SET username_base = replace(username_base, 'Í', 'i');
UPDATE users SET username_base = replace(username_base, 'Î', 'i');
UPDATE users SET username_base = replace(username_base, 'Ï', 'i');
UPDATE users SET username_base = replace(username_base, 'ì', 'i');
UPDATE users SET username_base = replace(username_base, 'í', 'i');
UPDATE users SET username_base = replace(username_base, 'î', 'i');
UPDATE users SET username_base = replace(username_base, 'ï', 'i');
UPDATE users SET username_base = replace(username_base, 'Ł', '');
UPDATE users SET username_base = replace(username_base, 'ł', '');
UPDATE users SET username_base = replace(username_base, 'Ñ', 'n');
UPDATE users SET username_base = replace(username_base, 'ñ', 'n');
UPDATE users SET username_base = replace(username_base, 'Ŋ', '');
UPDATE users SET username_base = replace(username_base, 'ŋ', '');
UPDATE users SET username_base = replace(username_base, 'Ń', 'n');
UPDATE users SET username_base = replace(username_base, 'ń', 'n');
UPDATE users SET username_base = replace(username_base, 'Œ', '');
UPDATE users SET username_base = replace(username_base, 'œ', '');
UPDATE users SET username_base = replace(username_base, 'Ø', '');
UPDATE users SET username_base = replace(username_base, 'ø', '');
UPDATE users SET username_base = replace(username_base, 'Ò', 'o');
UPDATE users SET username_base = replace(username_base, 'Ó', 'o');
UPDATE users SET username_base = replace(username_base, 'Ô', 'o');
UPDATE users SET username_base = replace(username_base, 'Õ', 'o');
UPDATE users SET username_base = replace(username_base, 'Ö', 'o');
UPDATE users SET username_base = replace(username_base, 'ò', 'o');
UPDATE users SET username_base = replace(username_base, 'ó', 'o');
UPDATE users SET username_base = replace(username_base, 'ô', 'o');
UPDATE users SET username_base = replace(username_base, 'õ', 'o');
UPDATE users SET username_base = replace(username_base, 'ö', 'o');
UPDATE users SET username_base = replace(username_base, 'Ş', 's');
UPDATE users SET username_base = replace(username_base, 'ş', 's');
UPDATE users SET username_base = replace(username_base, 'Ș', 's');
UPDATE users SET username_base = replace(username_base, 'ș', 's');
UPDATE users SET username_base = replace(username_base, 'Ś', 's');
UPDATE users SET username_base = replace(username_base, 'ś', 's');
UPDATE users SET username_base = replace(username_base, 'ß', '');
UPDATE users SET username_base = replace(username_base, 'Ŧ', '');
UPDATE users SET username_base = replace(username_base, 'ŧ', '');
UPDATE users SET username_base = replace(username_base, 'Ț', 't');
UPDATE users SET username_base = replace(username_base, 'ț', 't');
UPDATE users SET username_base = replace(username_base, 'Þ', '');
UPDATE users SET username_base = replace(username_base, 'þ', '');
UPDATE users SET username_base = replace(username_base, 'Ź', 'z');
UPDATE users SET username_base = replace(username_base, 'ź', 'z');
UPDATE users SET username_base = replace(username_base, 'Ż', 'z');
UPDATE users SET username_base = replace(username_base, 'ż', 'z');
UPDATE users SET username_base = replace(username_base, 'İ', 'i');
UPDATE users SET username_base = replace(username_base, 'ı', '');
UPDATE users SET username_base = replace(username_base, 'ſ', 's');
UPDATE users SET username_base = replace(username_base, 'Ę', 'e');
UPDATE users SET username_base = replace(username_base, 'ę', 'e');
UPDATE users SET username_base = replace(username_base, 'Ù', 'u');
UPDATE users SET username_base = replace(username_base, 'Ú', 'u');
UPDATE users SET username_base = replace(username_base, 'Û', 'u');
UPDATE users SET username_base = replace(username_base, 'Ü', 'u');
UPDATE users SET username_base = replace(username_base, 'ù', 'u');
UPDATE users SET username_base = replace(username_base, 'ú', 'u');
UPDATE users SET username_base = replace(username_base, 'û', 'u');
UPDATE users SET username_base = replace(username_base, 'ü', 'u');
UPDATE users SET username_base = replace(username_base, 'Ý', 'y');
UPDATE users SET username_base = replace(username_base, 'Ÿ', 'y');
UPDATE users SET username_base = replace(username_base, 'ý', 'y');
UPDATE users SET username_base = replace(username_base, 'ÿ', 'y');

UPDATE users SET username_base = lower(username_base);

UPDATE users SET username_base = replace(username_base, ' ', '-');
UPDATE users SET username_base = replace(username_base, char(9), '-');
UPDATE users SET username_base = replace(username_base, char(10), '-');
UPDATE users SET username_base = replace(username_base, char(13), '-');
UPDATE users SET username_base = replace(username_base, '''', '-');
UPDATE users SET username_base = replace(username_base, '.', '-');
UPDATE users SET username_base = replace(username_base, ',', '-');
UPDATE users SET username_base = replace(username_base, '_', '-');
UPDATE users SET username_base = replace(username_base, '/', '-');
UPDATE users SET username_base = replace(username_base, '(', '-');
UPDATE users SET username_base = replace(username_base, ')', '-');
UPDATE users SET username_base = replace(username_base, '&', '-');
UPDATE users SET username_base = replace(username_base, '+', '-');
UPDATE users SET username_base = replace(username_base, '!', '-');
UPDATE users SET username_base = replace(username_base, '?', '-');
UPDATE users SET username_base = replace(username_base, '"', '-');
UPDATE users SET username_base = replace(username_base, ':', '-');
UPDATE users SET username_base = replace(username_base, ';', '-');
UPDATE users SET username_base = replace(username_base, '@', '-');
UPDATE users SET username_base = replace(username_base, '#', '-');
UPDATE users SET username_base = replace(username_base, '$', '-');
UPDATE users SET username_base = replace(username_base, '%', '-');
UPDATE users SET username_base = replace(username_base, '*', '-');
UPDATE users SET username_base = replace(username_base, '=', '-');
UPDATE users SET username_base = replace(username_base, '<', '-');
UPDATE users SET username_base = replace(username_base, '>', '-');
UPDATE users SET username_base = replace(username_base, '[', '-');
UPDATE users SET username_base = replace(username_base, ']', '-');
UPDATE users SET username_base = replace(username_base, '{', '-');
UPDATE users SET username_base = replace(username_base, '}', '-');
UPDATE users SET username_base = replace(username_base, '|', '-');
UPDATE users SET username_base = replace(username_base, '\', '-');
UPDATE users SET username_base = replace(username_base, '^', '-');
UPDATE users SET username_base = replace(username_base, '~', '-');
UPDATE users SET username_base = replace(username_base, '`', '-');

UPDATE users SET username_base = replace(username_base, '--', '-');
UPDATE users SET username_base = replace(username_base, '--', '-');
UPDATE users SET username_base = replace(username_base, '--', '-');
UPDATE users SET username_base = replace(username_base, '--', '-');
UPDATE users SET username_base = replace(username_base, '--', '-');
UPDATE users SET username_base = replace(username_base, '--', '-');
UPDATE users SET username_base = trim(username_base, '-');

-- Anything still outside [a-z0-9-] (unfolded scripts, emoji, ...) cannot
-- become a valid handle character by character in SQL; fall back wholly.
UPDATE users SET username_base = ''
WHERE username_base GLOB '*[^a-z0-9-]*';

UPDATE users SET username_base = rtrim(substr(
  CASE
    WHEN username_base = '' THEN 'user'
    WHEN length(username_base) < 3 THEN username_base || '-user'
    ELSE username_base
  END,
  1, 30
), '-');

-- Mirrors RESERVED_USERNAMES in core/validation.py.
UPDATE users SET username_start = CASE
  WHEN username_base IN (
    'about', 'account', 'accounts', 'admin', 'administrator', 'api', 'auth',
    'billing', 'blog', 'callback', 'contact', 'create', 'dashboard', 'delete',
    'demo', 'developer', 'developers', 'docs', 'documentation', 'edit',
    'email', 'explore', 'health', 'help', 'home', 'index', 'invitation',
    'invite', 'legal', 'login', 'logout', 'mail', 'me', 'new', 'news', 'null',
    'oauth', 'official', 'password', 'payment', 'payments', 'pricing',
    'privacy', 'private', 'profile', 'public', 'register', 'reset', 'root',
    'search', 'security', 'session', 'sessions', 'settings', 'signin',
    'signup', 'staff', 'status', 'support', 'system', 'team', 'terms', 'test',
    'undefined', 'update', 'user', 'users', 'v1', 'verification', 'verify',
    'webhook', 'webhooks', 'well-known', 'www'
  ) THEN 2
  ELSE 1
END;

-- Pass A: plain slug, then "-2", "-3", ... by same-slug rank.
UPDATE users SET username = (
  SELECT CASE
    WHEN n = 1 THEN b
    ELSE rtrim(substr(b, 1, 30 - length('-' || n)), '-') || '-' || n
  END
  FROM (
    SELECT username_base AS b, (
      users.username_start + (
        SELECT COUNT(*) FROM users AS earlier
        WHERE earlier.username_base = users.username_base
          AND (
            earlier.created_at < users.created_at
            OR (
              earlier.created_at = users.created_at
              AND earlier.id < users.id
            )
          )
      )
    ) AS n
  )
);

-- Cross-collision passes: a suffixed handle can equal another user's
-- plain slug (ada-lovelace-2). The later duplicate by created_at/id
-- bumps to its next suffix. Four passes cover chains of such clashes;
-- each pass keys only off the immutable slug and rank.
UPDATE users SET username = (
  SELECT CASE
    WHEN n = 1 THEN b
    ELSE rtrim(substr(b, 1, 30 - length('-' || n)), '-') || '-' || n
  END
  FROM (
    SELECT username_base AS b, (
      users.username_start + 1 + (
        SELECT COUNT(*) FROM users AS earlier
        WHERE earlier.username_base = users.username_base
          AND (
            earlier.created_at < users.created_at
            OR (
              earlier.created_at = users.created_at
              AND earlier.id < users.id
            )
          )
      )
    ) AS n
  )
) WHERE EXISTS (
  SELECT 1 FROM users AS earlier
  WHERE earlier.username = users.username
    AND (
      earlier.created_at < users.created_at
      OR (
        earlier.created_at = users.created_at
        AND earlier.id < users.id
      )
    )
);

UPDATE users SET username = (
  SELECT CASE
    WHEN n = 1 THEN b
    ELSE rtrim(substr(b, 1, 30 - length('-' || n)), '-') || '-' || n
  END
  FROM (
    SELECT username_base AS b, (
      users.username_start + 2 + (
        SELECT COUNT(*) FROM users AS earlier
        WHERE earlier.username_base = users.username_base
          AND (
            earlier.created_at < users.created_at
            OR (
              earlier.created_at = users.created_at
              AND earlier.id < users.id
            )
          )
      )
    ) AS n
  )
) WHERE EXISTS (
  SELECT 1 FROM users AS earlier
  WHERE earlier.username = users.username
    AND (
      earlier.created_at < users.created_at
      OR (
        earlier.created_at = users.created_at
        AND earlier.id < users.id
      )
    )
);

UPDATE users SET username = (
  SELECT CASE
    WHEN n = 1 THEN b
    ELSE rtrim(substr(b, 1, 30 - length('-' || n)), '-') || '-' || n
  END
  FROM (
    SELECT username_base AS b, (
      users.username_start + 3 + (
        SELECT COUNT(*) FROM users AS earlier
        WHERE earlier.username_base = users.username_base
          AND (
            earlier.created_at < users.created_at
            OR (
              earlier.created_at = users.created_at
              AND earlier.id < users.id
            )
          )
      )
    ) AS n
  )
) WHERE EXISTS (
  SELECT 1 FROM users AS earlier
  WHERE earlier.username = users.username
    AND (
      earlier.created_at < users.created_at
      OR (
        earlier.created_at = users.created_at
        AND earlier.id < users.id
      )
    )
);

UPDATE users SET username = (
  SELECT CASE
    WHEN n = 1 THEN b
    ELSE rtrim(substr(b, 1, 30 - length('-' || n)), '-') || '-' || n
  END
  FROM (
    SELECT username_base AS b, (
      users.username_start + 4 + (
        SELECT COUNT(*) FROM users AS earlier
        WHERE earlier.username_base = users.username_base
          AND (
            earlier.created_at < users.created_at
            OR (
              earlier.created_at = users.created_at
              AND earlier.id < users.id
            )
          )
      )
    ) AS n
  )
) WHERE EXISTS (
  SELECT 1 FROM users AS earlier
  WHERE earlier.username = users.username
    AND (
      earlier.created_at < users.created_at
      OR (
        earlier.created_at = users.created_at
        AND earlier.id < users.id
      )
    )
);

-- Safety net: in case a collision chain exceeds the four bump passes or
-- truncation clashes create identical candidates, append an alphanumeric
-- fragment derived from the primary key to guarantee uniqueness before
-- creating the index.
UPDATE users SET username = (
  rtrim(substr(username, 1, 21), '-') || '-' || lower(substr(replace(replace(id, '-', ''), ' ', ''), 1, 8))
) WHERE EXISTS (
  SELECT 1 FROM users AS earlier
  WHERE earlier.username = users.username
    AND (
      earlier.created_at < users.created_at
      OR (
        earlier.created_at = users.created_at
        AND earlier.id < users.id
      )
    )
);

ALTER TABLE users DROP COLUMN username_base;
ALTER TABLE users DROP COLUMN username_start;

CREATE UNIQUE INDEX idx_users_username ON users (username);
