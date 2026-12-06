-- CLI Contract Review fee-benchmark app: Release 0A foundation (CLI-US-001..006).
-- Applied by the database OWNER (migration login). The app itself connects as
-- the least-privilege role cli_fb_app, which this file creates (NOLOGIN) and grants.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cli_fb_app') THEN
    CREATE ROLE cli_fb_app NOLOGIN;
  END IF;
END
$$;

-- Which environment this database belongs to (CLI-US-001). The app refuses to
-- start if APP_ENV does not match, so staging can never point at production.
CREATE TABLE instance_meta (
  id          integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  app_name    text        NOT NULL CHECK (app_name = 'cli-fee-benchmark'),
  environment text        NOT NULL CHECK (environment IN ('development','test','staging','production','restore-test')),
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
  id              bigserial PRIMARY KEY,
  email           text        NOT NULL,
  email_norm      text        NOT NULL UNIQUE,
  display_name    text        NOT NULL DEFAULT '',
  role            text        NOT NULL CHECK (role IN ('admin','reviewer')),
  status          text        NOT NULL CHECK (status IN ('invited','active','deactivated')),
  password_hash   text,
  password_set_at timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  deactivated_at  timestamptz
);

-- Server-side sessions: the cookie holds a random token; only its SHA-256 is stored.
CREATE TABLE user_sessions (
  id             bigserial PRIMARY KEY,
  token_hash     text        NOT NULL UNIQUE,
  user_id        bigint      NOT NULL REFERENCES users(id),
  created_at     timestamptz NOT NULL,
  last_seen_at   timestamptz NOT NULL,
  revoked_at     timestamptz,
  revoked_reason text
);
CREATE INDEX user_sessions_user_idx ON user_sessions (user_id) WHERE revoked_at IS NULL;

-- One-time set-password links (invite and reset). Only the SHA-256 of the token is stored.
CREATE TABLE set_password_links (
  id            bigserial PRIMARY KEY,
  user_id       bigint      NOT NULL REFERENCES users(id),
  token_hash    text        NOT NULL UNIQUE,
  created_at    timestamptz NOT NULL,
  expires_at    timestamptz NOT NULL,
  used_at       timestamptz,
  superseded_at timestamptz,
  created_by    bigint      REFERENCES users(id)
);
CREATE INDEX set_password_links_user_idx ON set_password_links (user_id);

-- Failed sign-in counter per normalized email (also for unknown emails, so
-- lockout behaviour never reveals whether an account exists).
CREATE TABLE login_throttle (
  email_norm        text PRIMARY KEY,
  failures          integer     NOT NULL,
  window_started_at timestamptz NOT NULL,
  locked_until      timestamptz
);

CREATE TABLE app_settings (
  key        text PRIMARY KEY,
  value      jsonb       NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by bigint      REFERENCES users(id)
);

-- Private file storage index. Bytes live in STORAGE_DIR (never web-served).
CREATE TABLE stored_files (
  id            bigserial PRIMARY KEY,
  original_name text        NOT NULL,
  content_type  text        NOT NULL,
  size_bytes    bigint      NOT NULL,
  sha256        text        NOT NULL,
  storage_key   text        NOT NULL UNIQUE,
  uploaded_by   bigint      NOT NULL REFERENCES users(id),
  uploaded_at   timestamptz NOT NULL DEFAULT now(),
  removed_at    timestamptz,
  removed_by    bigint      REFERENCES users(id)
);

-- Append-only audit log (CLI-US-005). Timestamps are stored in UTC (timestamptz).
CREATE TABLE audit_log (
  id          bigserial PRIMARY KEY,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  user_id     bigint      REFERENCES users(id),
  user_email  text,
  action      text        NOT NULL,
  object_type text        NOT NULL,
  object_id   text,
  old_values  jsonb,
  new_values  jsonb,
  details     jsonb
);
CREATE INDEX audit_log_occurred_idx    ON audit_log (occurred_at DESC, id DESC);
CREATE INDEX audit_log_user_idx        ON audit_log (user_id, occurred_at DESC);
CREATE INDEX audit_log_action_idx      ON audit_log (action, occurred_at DESC);
CREATE INDEX audit_log_object_type_idx ON audit_log (object_type, occurred_at DESC);

-- Belt and braces: even a login that somehow had UPDATE/DELETE rights cannot
-- change or remove audit entries.
CREATE FUNCTION audit_log_block_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only';
END
$$;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_block_change();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION audit_log_block_change();

-- Least-privilege grants for the app login.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO cli_fb_app;
GRANT SELECT ON instance_meta TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE ON users, user_sessions, set_password_links, app_settings, stored_files TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON login_throttle TO cli_fb_app;
GRANT SELECT, INSERT ON audit_log TO cli_fb_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO cli_fb_app;
