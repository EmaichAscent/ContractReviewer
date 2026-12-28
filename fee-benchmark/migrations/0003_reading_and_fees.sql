-- CLI fee-benchmark Release 1A: unit bases, fee types, fee records, document reading
-- (CLI-US-022 through CLI-US-031). Applied by the database owner.
-- Existing stored_files rows stay at processing status Uploaded so Admin can
-- queue them later with "Read existing files". The app login cli_fb_app
-- receives grants at the bottom and never needs owner rights at runtime.

ALTER TABLE stored_files
  ADD COLUMN processing_status text NOT NULL DEFAULT 'Uploaded'
    CHECK (processing_status IN ('Uploaded','Reading','Read','Extracting','Extracted','Not applicable','Failed')),
  ADD COLUMN failure_reason text
    CHECK (failure_reason IS NULL OR failure_reason IN (
      'Password protected','Corrupt file','No text found after OCR','Timed out','No data found')),
  ADD COLUMN retry_count integer NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
  ADD COLUMN next_retry_at timestamptz,
  ADD COLUMN step_started_at timestamptz,
  ADD COLUMN read_queued boolean NOT NULL DEFAULT false,
  ADD COLUMN contains_tracked_changes boolean NOT NULL DEFAULT false,
  ADD COLUMN pdf_copy_key text,
  ADD COLUMN hidden_sheet_notes text NOT NULL DEFAULT '',
  ADD COLUMN fee_count integer NOT NULL DEFAULT 0;

CREATE INDEX stored_files_processing_idx ON stored_files (processing_status, read_queued)
  WHERE removed_at IS NULL;

CREATE TABLE unit_bases (
  id          bigserial PRIMARY KEY,
  name        text        NOT NULL CHECK (char_length(name) BETWEEN 1 AND 100),
  name_norm   text        NOT NULL UNIQUE,
  seed_key    text        UNIQUE,
  sort_order  integer     NOT NULL,
  retired_at  timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE fee_groups (
  id          bigserial PRIMARY KEY,
  name        text        NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
  name_norm   text        NOT NULL UNIQUE,
  seed_key    text        UNIQUE,
  sort_order  integer     NOT NULL,
  retired_at  timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE fee_types (
  id                    bigserial PRIMARY KEY,
  group_id              bigint      NOT NULL REFERENCES fee_groups(id),
  name                  text        NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
  name_norm             text        NOT NULL UNIQUE,
  seed_key              text        UNIQUE,
  sort_order            integer     NOT NULL,
  default_unit_basis_id bigint      REFERENCES unit_bases(id),
  tiered                boolean     NOT NULL DEFAULT false,
  notes                 text        NOT NULL DEFAULT '',
  unit_basis_note       text        NOT NULL DEFAULT '',
  retired_at            timestamptz,
  created_at            timestamptz NOT NULL DEFAULT now(),
  updated_at            timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX fee_types_group_idx ON fee_types (group_id, sort_order, id);

CREATE TABLE fee_type_aliases (
  id          bigserial PRIMARY KEY,
  fee_type_id bigint      NOT NULL REFERENCES fee_types(id),
  name        text        NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
  name_norm   text        NOT NULL UNIQUE,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE fees (
  id                bigserial PRIMARY KEY,
  name_as_written   text        NOT NULL CHECK (char_length(name_as_written) BETWEEN 1 AND 500),
  fee_type_id       bigint      REFERENCES fee_types(id),
  amount_kind       text        NOT NULL
    CHECK (amount_kind IN ('Dollar amount','Percentage','At cost','Included / no charge','Other (text)')),
  amount            numeric,
  amount_text       text        NOT NULL DEFAULT '',
  unit_basis_id     bigint      REFERENCES unit_bases(id),
  source_file_id    bigint      REFERENCES stored_files(id),
  source_page       integer,
  source_sheet      text,
  source_cell_range text,
  source_text       text        NOT NULL DEFAULT '',
  confidence_label  text        CHECK (confidence_label IS NULL OR confidence_label IN ('High','Medium','Low')),
  client_state      text,
  as_read_snapshot  jsonb       NOT NULL,
  state             text        NOT NULL DEFAULT 'Proposed'
    CHECK (state IN ('Proposed','Approved','Rejected','Auto-accepted')),
  created_at        timestamptz NOT NULL DEFAULT now(),
  created_by        bigint      REFERENCES users(id),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  updated_by        bigint      REFERENCES users(id)
);
CREATE INDEX fees_file_idx ON fees (source_file_id);
CREATE INDEX fees_type_idx ON fees (fee_type_id);

CREATE TABLE fee_tiers (
  id          bigserial PRIMARY KEY,
  fee_id      bigint      NOT NULL REFERENCES fees(id),
  sort_order  integer     NOT NULL,
  lower_bound numeric,
  upper_bound numeric,
  rate        numeric
);

CREATE TABLE file_pages (
  id              bigserial PRIMARY KEY,
  file_id         bigint      NOT NULL REFERENCES stored_files(id),
  page_number     integer     NOT NULL CHECK (page_number >= 1),
  body            text        NOT NULL DEFAULT '',
  page_kind       text        NOT NULL CHECK (page_kind IN ('Has text','Needs OCR')),
  ocr_applied     boolean     NOT NULL DEFAULT false,
  ocr_confidence  numeric,
  low_quality     boolean     NOT NULL DEFAULT false,
  rotation        integer     NOT NULL DEFAULT 0,
  cells           jsonb,
  UNIQUE (file_id, page_number)
);

CREATE TABLE file_tables (
  id          bigserial PRIMARY KEY,
  file_id     bigint      NOT NULL REFERENCES stored_files(id),
  table_index integer     NOT NULL,
  grid        jsonb       NOT NULL,
  UNIQUE (file_id, table_index)
);

CREATE TABLE file_sheets (
  id          bigserial PRIMARY KEY,
  file_id     bigint      NOT NULL REFERENCES stored_files(id),
  sheet_name  text        NOT NULL,
  hidden      boolean     NOT NULL DEFAULT false,
  grid        jsonb,
  merged      jsonb,
  UNIQUE (file_id, sheet_name)
);

CREATE TABLE file_processing_events (
  id          bigserial PRIMARY KEY,
  file_id     bigint      NOT NULL REFERENCES stored_files(id),
  status      text        NOT NULL,
  occurred_at timestamptz NOT NULL DEFAULT now()
);

-- as_read_snapshot is the immutable copy of the values as first saved.
CREATE FUNCTION fees_keep_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.as_read_snapshot IS DISTINCT FROM OLD.as_read_snapshot THEN
    RAISE EXCEPTION 'as_read_snapshot is immutable';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER fees_snapshot_immutable BEFORE UPDATE ON fees
  FOR EACH ROW EXECUTE FUNCTION fees_keep_snapshot();

-- Fees are never deleted.
CREATE FUNCTION fees_block_delete() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'fees are never deleted';
END
$$;
CREATE TRIGGER fees_no_delete BEFORE DELETE ON fees
  FOR EACH ROW EXECUTE FUNCTION fees_block_delete();

GRANT SELECT, INSERT, UPDATE ON unit_bases, fee_groups, fee_types,
  fees, file_processing_events TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON fee_type_aliases, fee_tiers, file_pages, file_tables, file_sheets TO cli_fb_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO cli_fb_app;
