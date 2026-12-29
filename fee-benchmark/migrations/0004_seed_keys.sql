-- Add immutable seed keys on databases that already applied the first 0003.
-- Fresh databases already have these columns from 0003. The app login needs
-- no extra grant: seed_key is a column on tables cli_fb_app can already update.

ALTER TABLE unit_bases ADD COLUMN IF NOT EXISTS seed_key text;
ALTER TABLE fee_groups ADD COLUMN IF NOT EXISTS seed_key text;
ALTER TABLE fee_types ADD COLUMN IF NOT EXISTS seed_key text;

CREATE UNIQUE INDEX IF NOT EXISTS unit_bases_seed_key_uidx ON unit_bases (seed_key);
CREATE UNIQUE INDEX IF NOT EXISTS fee_groups_seed_key_uidx ON fee_groups (seed_key);
CREATE UNIQUE INDEX IF NOT EXISTS fee_types_seed_key_uidx ON fee_types (seed_key);
