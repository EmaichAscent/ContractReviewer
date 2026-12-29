-- CLI fee-benchmark Release 1B: fee extraction, matching, near-duplicates,
-- classification and date suggestions (CLI-US-018 to CLI-US-020, CLI-US-032
-- to CLI-US-036). Applied by the database owner. Never edits 0001-0004.
-- The app login cli_fb_app receives grants at the bottom.

ALTER TABLE stored_files
  ADD COLUMN extract_queued boolean NOT NULL DEFAULT false,
  ADD COLUMN duplicate_excluded boolean NOT NULL DEFAULT false,
  ADD COLUMN suggested_classification text,
  ADD COLUMN suggestion_reason text NOT NULL DEFAULT '',
  ADD COLUMN suggested_dates jsonb,
  ADD COLUMN date_suggestion_ignored boolean NOT NULL DEFAULT false;

ALTER TABLE fees
  ADD COLUMN notes text NOT NULL DEFAULT '',
  ADD COLUMN match_method text
    CHECK (match_method IS NULL OR match_method IN ('Name', 'Alternate name')),
  ADD COLUMN needs_unit_basis boolean NOT NULL DEFAULT false,
  ADD COLUMN tier_label text
    CHECK (tier_label IS NULL OR tier_label IN ('Tiers overlap', 'Gap between tiers')),
  ADD COLUMN origin text NOT NULL DEFAULT 'staff'
    CHECK (origin IN ('staff', 'extracted')),
  ADD COLUMN staff_edited boolean NOT NULL DEFAULT false,
  ADD COLUMN replaced_at timestamptz,
  ADD COLUMN source_pages text NOT NULL DEFAULT '';

ALTER TABLE file_tables
  ADD COLUMN page_number integer;

CREATE TABLE near_duplicate_flags (
  id            bigserial PRIMARY KEY,
  file_id       bigint      NOT NULL REFERENCES stored_files(id),
  other_file_id bigint      NOT NULL REFERENCES stored_files(id),
  reason        text        NOT NULL CHECK (reason IN ('name', 'text')),
  resolved      text        CHECK (resolved IS NULL OR resolved IN ('not_duplicate', 'excluded')),
  created_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (file_id, other_file_id),
  CHECK (file_id <> other_file_id)
);
CREATE INDEX near_duplicate_flags_file_idx ON near_duplicate_flags (file_id) WHERE resolved IS NULL;

CREATE TABLE extract_existing_runs (
  id               bigserial PRIMARY KEY,
  ran_at           timestamptz NOT NULL DEFAULT now(),
  files_processed  integer     NOT NULL,
  fees_found       integer     NOT NULL,
  failures         integer     NOT NULL
);

CREATE INDEX fees_file_current_idx ON fees (source_file_id) WHERE replaced_at IS NULL;

GRANT SELECT, INSERT, UPDATE ON stored_files, fees TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON near_duplicate_flags TO cli_fb_app;
GRANT SELECT, INSERT ON extract_existing_runs TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON file_tables TO cli_fb_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO cli_fb_app;
