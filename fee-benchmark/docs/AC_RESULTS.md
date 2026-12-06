# Release 0A acceptance criteria results (local, made-up data)

Run: `python -m pytest -v` against local PostgreSQL 17, Dec 6, 2026. 52 tests, 52 passed.
"Pass (local)" means verified by an automated test on Engineer's machine. Nothing is deployed;
"Tested in staging" in the Definition of Done is still open for every story.

| Story | AC | Result | Test(s) in `tests/` |
|---|---|---|---|
| CLI-US-001 | AC1 | Pass (local, two simulated environments) | `test_us001_ac1_upload_in_staging_never_appears_in_production_and_reverse`, `test_us001_ac1_app_refuses_to_start_against_another_environments_database_or_storage` |
| CLI-US-001 | AC2 | Partial: local DB rights pass; production written list pending | `test_us001_ac2_only_this_apps_logins_hold_rights_on_its_database` + `docs/ENVIRONMENTS.md` |
| CLI-US-001 | AC3 | Pass (local, simulated proxy header) | `test_us001_ac3_http_is_redirected_to_https_with_no_page_content` |
| CLI-US-001 | AC4 | Pass (local) | `test_us001_ac4_stored_file_is_never_served_to_someone_not_signed_in` |
| CLI-US-001 | AC5 | Pass (local round trip); real nightly production backup pending | `test_us001_ac5_backup_restores_into_a_separate_database_with_matching_counts_and_files` |
| CLI-US-002 | AC1 | Pass | `test_us002_ac1_correct_email_and_password_opens_library_and_starts_session` |
| CLI-US-002 | AC2 | Pass | `test_us002_ac2_wrong_password_and_unknown_email_get_identical_message` |
| CLI-US-002 | AC3 | Pass | `test_us002_ac3_sixth_attempt_after_five_wrong_passwords_is_locked_even_with_right_password`, `test_us002_ac3_unknown_email_locks_the_same_way` |
| CLI-US-002 | AC4 | Pass | `test_us002_ac4_sixty_idle_minutes_sends_user_to_sign_in_with_no_data` |
| CLI-US-002 | AC5 | Pass (server side: no-store + re-request; no real browser) | `test_us002_ac5_after_sign_out_back_button_shows_no_library_data` |
| CLI-US-002 | AC6 | Pass (library and file addresses; fee addresses do not exist yet) | `test_us002_ac6_not_signed_in_library_file_and_api_addresses_show_sign_in_and_no_data` |
| CLI-US-002 | AC7 | Pass | `test_us002_ac7_no_create_account_link_and_sign_up_addresses_return_404` |
| CLI-US-002 | AC8 | Pass | `test_us002_ac8_deactivated_account_with_correct_password_gets_same_message` |
| CLI-US-003 | AC1 | Pass | `test_us003_ac1_invite_creates_invited_account_and_shows_24h_one_time_link_without_email` |
| CLI-US-003 | AC2 | Pass | `test_us003_ac2_used_or_expired_link_shows_expired_and_sets_no_password` |
| CLI-US-003 | AC3 | Pass | `test_us003_ac3_same_email_again_is_refused` |
| CLI-US-003 | AC4 | Pass | `test_us003_ac4_reviewer_cannot_change_a_role` |
| CLI-US-003 | AC5 | Pass | `test_us003_ac5_new_role_applies_on_next_request_without_signing_in_again` |
| CLI-US-003 | AC6 | Pass (session ends on the very next request; files kept. Tags/fee decisions do not exist yet) | `test_us003_ac6_deactivation_ends_open_session_refuses_sign_in_and_keeps_their_work` |
| CLI-US-003 | AC7 | Pass | `test_us003_ac7_only_active_admin_cannot_deactivate_or_demote_herself` |
| CLI-US-003 | AC8 | Pass | `test_us003_ac8_new_link_cancels_older_link`, `test_us003_ac8_new_link_works_as_password_reset_for_active_user` |
| CLI-US-003 | AC9 | Pass (local seed with placeholder; production pending) | `test_us003_ac9_first_setup_creates_exactly_one_active_admin_andrea`, `test_us003_ac9_seed_never_accepts_a_short_password` |
| CLI-US-003 | AC10 | Pass | `test_us003_ac10_domain_limit_off_by_default_accepts_any_domain` |
| CLI-US-003 | AC11 | Pass | `test_us003_ac11_domain_limit_on_refuses_other_domains` |
| CLI-US-004 | AC1 | Pass | `test_us004_ac1_reviewer_gets_403_and_no_user_data_from_users_page_and_api` |
| CLI-US-004 | AC2 | Pass (fee-type and suggestion screens are 0A placeholders) | `test_us004_ac2_reviewer_gets_403_on_audit_fee_type_suggestion_and_remove_file` |
| CLI-US-004 | AC3 | Pass (same note) | `test_us004_ac3_admin_gets_200_on_the_same_addresses` |
| CLI-US-004 | AC4 | Pass | `test_us004_ac4_reviewer_menu_hides_admin_only_items` |
| CLI-US-004 | AC5 | Pass, with story conflict noted (set-password link must also be public) | `test_us004_ac5_signed_out_api_calls_get_401_and_only_sign_in_and_health_are_public` |
| CLI-US-004 | AC6 | Pass (CI workflow added; not yet run on GitHub) | `test_us004_ac6_every_route_declares_a_role`, `test_us004_ac6_a_new_route_without_a_role_fails_the_check_and_is_refused`, `test_us004_ac6_app_refuses_to_start_with_an_undeclared_route` |
| CLI-US-005 | AC1 | Pass for every 0A action; later actions are built in their own stories | `test_us005_ac1_every_release_0a_action_writes_one_entry_within_5_seconds` |
| CLI-US-005 | AC2 | Pass | `test_us005_ac2_field_change_holds_old_and_new_value` |
| CLI-US-005 | AC3 | Pass | `test_us005_ac3_failed_validation_writes_no_change_entry` |
| CLI-US-005 | AC4 | Pass | `test_us005_ac4_app_login_has_insert_and_read_only_on_the_log` |
| CLI-US-005 | AC5 | Pass | `test_us005_ac5_if_the_log_entry_cannot_be_written_the_change_rolls_back` |
| CLI-US-005 | AC6 | Pass | `test_us005_ac6_log_never_contains_passwords_hashes_links_tokens_or_document_text` |
| CLI-US-006 | AC1 | Pass (100,001 entries, 0.04 s locally) | `test_us006_ac1_100k_entries_newest_50_first_in_under_3_seconds` |
| CLI-US-006 | AC2 | Pass | `test_us006_ac2_four_filters_together_show_only_matches_with_count` |
| CLI-US-006 | AC3 | Pass | `test_us006_ac3_field_change_entry_shows_old_and_new_side_by_side` |
| CLI-US-006 | AC4 | Pass | `test_us006_ac4_filter_with_no_matches_shows_empty_state` |
| CLI-US-006 | AC5 | Pass | `test_us006_ac5_reviewer_gets_403_on_audit_log` |
| CLI-US-006 | AC6 | Pass | `test_us006_ac6_no_edit_or_delete_controls_exist` |

Extra hardening tests: `test_security_extras.py` (CSRF on every form, no off-site redirect after sign-in, security headers), `test_us002_passwords_stored_only_as_salted_hash`.
