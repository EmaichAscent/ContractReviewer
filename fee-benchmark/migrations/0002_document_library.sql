-- CLI fee-benchmark Release 0B: document library (CLI-US-008 through CLI-US-017, CLI-US-021).
-- Applied by the database owner. The app login cli_fb_app receives grants at the bottom.

CREATE TABLE clients (
  id          bigserial PRIMARY KEY,
  name        text        NOT NULL CHECK (char_length(name) BETWEEN 1 AND 100),
  name_norm   text        NOT NULL UNIQUE,
  city        text        NOT NULL CHECK (char_length(city) BETWEEN 1 AND 100),
  state       text        NOT NULL CHECK (char_length(state) = 2),
  created_at  timestamptz NOT NULL DEFAULT now(),
  created_by  bigint      NOT NULL REFERENCES users(id),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  updated_by  bigint      REFERENCES users(id)
);

ALTER TABLE stored_files
  ADD COLUMN classification text NOT NULL DEFAULT 'unclassified'
    CHECK (classification IN ('unclassified','agreement','template','sample','draft','proposal','scorecard','form','other')),
  ADD COLUMN attached_to bigint REFERENCES stored_files(id),
  ADD COLUMN package_role text
    CHECK (package_role IS NULL OR package_role IN ('exhibit','addendum','fee_schedule','amendment')),
  ADD COLUMN client_id bigint REFERENCES clients(id),
  ADD COLUMN contract_date date,
  ADD COLUMN contract_year integer,
  ADD COLUMN contract_precision text
    CHECK (contract_precision IS NULL OR contract_precision IN ('full','year')),
  ADD COLUMN contract_date_type text
    CHECK (contract_date_type IS NULL OR contract_date_type IN ('effective','signing','other')),
  ADD COLUMN age_flag text NOT NULL DEFAULT 'unknown'
    CHECK (age_flag IN ('older','no','unknown')),
  ADD COLUMN removed_reason text;

ALTER TABLE stored_files
  ADD CONSTRAINT stored_files_not_self_attach CHECK (attached_to IS NULL OR attached_to <> id),
  ADD CONSTRAINT stored_files_attachment_shape CHECK (
    (attached_to IS NULL AND package_role IS NULL)
    OR (attached_to IS NOT NULL AND package_role IS NOT NULL)
  ),
  ADD CONSTRAINT stored_files_contract_shape CHECK (
    (contract_precision IS NULL AND contract_date IS NULL AND contract_year IS NULL AND contract_date_type IS NULL)
    OR (contract_precision = 'year' AND contract_date IS NULL AND contract_year IS NOT NULL AND contract_date_type IS NOT NULL)
    OR (contract_precision = 'full' AND contract_date IS NOT NULL AND contract_year IS NOT NULL AND contract_date_type IS NOT NULL)
  );

-- Lookup only. Not unique: a removed file must not block storing the same bytes again (CLI-US-010).
CREATE INDEX stored_files_active_sha_idx ON stored_files (sha256) WHERE removed_at IS NULL;
CREATE INDEX stored_files_uploaded_idx ON stored_files (uploaded_at DESC, id DESC);
CREATE INDEX stored_files_attached_idx ON stored_files (attached_to);
CREATE INDEX stored_files_client_idx ON stored_files (client_id);

-- One row each time the monthly older-than-5-years refresh runs (CLI-US-017).
-- Schedule is 00:05 ET on the 1st. Nothing in this migration installs that schedule.
CREATE TABLE age_flag_runs (
  id             bigserial PRIMARY KEY,
  ran_at         timestamptz NOT NULL,
  as_of_date     date        NOT NULL,
  newly_flagged  integer     NOT NULL
);

GRANT SELECT, INSERT, UPDATE ON clients TO cli_fb_app;
GRANT SELECT, INSERT ON age_flag_runs TO cli_fb_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO cli_fb_app;
