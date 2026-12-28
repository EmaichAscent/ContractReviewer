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

# Release 0B acceptance criteria results (local, made-up data)

Run: `python -m pytest -q` from `fee-benchmark/` against local PostgreSQL 16, Dec 15, 2026.
138 passed, 0 failed. That count includes every Release 0A test. Nothing was deployed.

Andrea, Dec 15, 2026 (5:59 PM ET): the older-than-5-years flag refreshes monthly, not nightly.
TC-017-5 is the monthly job at 00:05 ET on the 1st. The command is `manage.py recalculate-age-flags`.
It is not scheduled on Railway.

TC-016-5, TC-017-6, and TC-021-5 are deferred to Release 1C. They are not counted as passes.

A duplicate (CLI-US-010) counts as refused in the batch summary "N stored, M refused", and its row says "Duplicate of ...".

| Story | TC | Result | Test |
|---|---|---|---|
| CLI-US-008 | TC-008-1 | Pass | `test_tc_008_1_one_pdf_is_stored_and_shows_uploaded` |
| CLI-US-008 | TC-008-2 | Pass | `test_tc_008_2_twenty_five_mixed_files_each_get_a_result_row` |
| CLI-US-008 | TC-008-3 | Pass | `test_tc_008_3_wrong_types_are_refused_and_the_rest_of_the_batch_is_stored` |
| CLI-US-008 | TC-008-4 | Pass | `test_tc_008_4_a_file_over_50_mb_is_refused` |
| CLI-US-008 | TC-008-5 | Pass | `test_tc_008_5_exe_renamed_to_pdf_is_refused` |
| CLI-US-008 | TC-008-6 | Pass | `test_tc_008_6_an_empty_file_is_refused` |
| CLI-US-008 | TC-008-7 | Pass | `test_tc_008_7_stored_bytes_match_the_source_and_the_checksum_is_saved` |
| CLI-US-008 | TC-008-8 | Pass | `test_tc_008_8_a_dropped_upload_leaves_no_file_and_says_try_again` |
| CLI-US-008 | TC-008-9 | Pass | `test_tc_008_9_upload_requires_sign_in_and_both_roles_can_upload` |
| CLI-US-008 | TC-008-10 | Pass | `test_tc_008_10_detail_shows_name_size_uploader_and_time_and_an_audit_entry` |
| CLI-US-009 | TC-009-1 | Pass | `test_tc_009_1_first_50_of_135_files_newest_first` |
| CLI-US-009 | TC-009-2 | Pass | `test_tc_009_2_search_matches_file_name_without_case` |
| CLI-US-009 | TC-009-3 | Pass | `test_tc_009_3_filters_for_classification_status_state_and_age_flag` |
| CLI-US-009 | TC-009-4 | Pass | `test_tc_009_4_detail_shows_the_row_fields_the_package_and_download` |
| CLI-US-009 | TC-009-5 | Pass | `test_tc_009_5_download_matches_the_stored_checksum_and_is_audited` |
| CLI-US-009 | TC-009-6 | Pass | `test_tc_009_6_empty_library_invites_an_upload` |
| CLI-US-009 | TC-009-7 | Pass | `test_tc_009_7_a_missing_file_is_404` |
| CLI-US-009 | TC-009-8 | Pass | `test_tc_009_8_download_without_a_session_is_401` |
| CLI-US-010 | TC-010-1 | Pass | `test_tc_010_1_same_bytes_and_a_different_name_are_refused_with_a_link` |
| CLI-US-010 | TC-010-2 | Pass | `test_tc_010_2_same_name_and_different_bytes_are_stored` |
| CLI-US-010 | TC-010-3 | Pass | `test_tc_010_3_the_second_copy_in_a_batch_is_a_duplicate_of_the_first` |
| CLI-US-010 | TC-010-4 | Pass | `test_tc_010_4_a_removed_file_does_not_block_uploading_the_same_bytes` |
| CLI-US-010 | TC-010-5 | Pass | `test_tc_010_5_a_refused_duplicate_is_in_the_audit_log` |
| CLI-US-010 | TC-010-6 | Pass | `test_tc_010_6_a_reviewer_gets_the_same_duplicate_result_as_an_admin` |
| CLI-US-011 | TC-011-1 | Pass | `test_tc_011_1_a_new_file_is_unclassified_and_not_counted` |
| CLI-US-011 | TC-011-2 | Pass | `test_tc_011_2_choosing_agreement_saves_and_is_audited` |
| CLI-US-011 | TC-011-3 | Pass | `test_tc_011_3_the_classification_list_has_exactly_eight_choices` |
| CLI-US-011 | TC-011-4 | Pass | `test_tc_011_4_a_value_outside_the_list_is_refused` |
| CLI-US-011 | TC-011-5 | Pass | `test_tc_011_5_changing_the_main_file_warns_that_attachments_stop_counting` |
| CLI-US-011 | TC-011-6 | Pass | `test_tc_011_6_one_classification_applies_to_the_selection_with_one_audit_each` |
| CLI-US-011 | TC-011-7 | Pass | `test_tc_011_7_anything_other_than_agreement_shows_not_counted` |
| CLI-US-011 | TC-011-8 | Pass | `test_tc_011_8_a_reviewer_and_an_admin_can_each_classify` |
| CLI-US-012 | TC-012-1 | Pass | `test_tc_012_1_an_exhibit_shows_under_its_agreement_and_the_package_counts_as_one` |
| CLI-US-012 | TC-012-2 | Pass | `test_tc_012_2_the_role_list_has_exactly_four_choices` |
| CLI-US-012 | TC-012-3 | Pass | `test_tc_012_3_a_file_that_is_not_an_agreement_cannot_be_attached` |
| CLI-US-012 | TC-012-4 | Pass | `test_tc_012_4_a_file_cannot_be_attached_to_two_agreements` |
| CLI-US-012 | TC-012-5 | Pass | `test_tc_012_5_an_attached_file_cannot_have_its_own_attachments` |
| CLI-US-012 | TC-012-6 | Pass | `test_tc_012_6_a_file_cannot_be_attached_to_itself` |
| CLI-US-012 | TC-012-7 | Pass | `test_tc_012_7_detach_makes_the_file_its_own_package_and_is_audited` |
| CLI-US-012 | TC-012-8 | Pass | `test_tc_012_8_an_attached_file_shows_the_main_files_client_and_date_and_cannot_differ` |
| CLI-US-012 | TC-012-9 | Pass | `test_tc_012_9_a_reviewer_and_an_admin_can_attach_and_detach` |
| CLI-US-013 | TC-013-1 | Pass | `test_tc_013_1_pick_an_existing_client_or_add_one_with_city_and_state` |
| CLI-US-013 | TC-013-2 | Pass | `test_tc_013_2_a_different_case_and_a_trailing_space_match_the_existing_client` |
| CLI-US-013 | TC-013-3 | Pass | `test_tc_013_3_empty_long_or_incomplete_clients_are_refused` |
| CLI-US-013 | TC-013-4 | Pass | `test_tc_013_4_an_attached_file_shows_the_same_client_city_and_state` |
| CLI-US-013 | TC-013-5 | Pass | `test_tc_013_5_client_names_stay_out_of_addresses_titles_and_browser_storage` |
| CLI-US-013 | TC-013-6 | Pass | `test_tc_013_6_only_an_admin_can_rename_or_change_a_client_address` |
| CLI-US-013 | TC-013-7 | Pass | `test_tc_013_7_the_library_can_be_filtered_by_client` |
| CLI-US-013 | TC-013-8 | Pass | `test_tc_013_8_changing_a_clients_city_or_state_updates_every_tagged_package` |
| CLI-US-014 | TC-014-1 | Pass | `test_tc_014_1_a_package_shows_the_clients_state_and_city` |
| CLI-US-014 | TC-014-2 | Pass | `test_tc_014_2_a_package_with_no_client_has_a_blank_location` |
| CLI-US-014 | TC-014-3 | Pass | `test_tc_014_3_an_address_change_shows_on_every_package_for_that_client` |
| CLI-US-014 | TC-014-4 | Pass | `test_tc_014_4_moving_a_package_to_another_client_shows_the_new_location` |
| CLI-US-014 | TC-014-5 | Pass | `test_tc_014_5_an_attached_file_shows_the_main_files_location` |
| CLI-US-014 | TC-014-6 | Pass | `test_tc_014_6_the_library_filters_by_the_clients_state` |
| CLI-US-014 | TC-014-7 | Pass | `test_tc_014_7_a_package_has_no_location_field_and_the_location_address_is_404` |
| CLI-US-014 | TC-014-8 | Pass | `test_tc_014_8_a_reviewer_and_an_admin_can_filter_the_library_by_state` |
| CLI-US-015 | TC-015-1 | Pass | `test_tc_015_1_a_full_effective_date_shows_as_a_month_day_and_year` |
| CLI-US-015 | TC-015-2 | Pass | `test_tc_015_2_a_year_only_date_is_labeled_year_only` |
| CLI-US-015 | TC-015-3 | Pass | `test_tc_015_3_a_date_that_is_not_real_is_refused` |
| CLI-US-015 | TC-015-4 | Pass | `test_tc_015_4_a_date_more_than_one_year_ahead_is_refused` |
| CLI-US-015 | TC-015-5 | Pass | `test_tc_015_5_a_date_before_1990_is_refused` |
| CLI-US-015 | TC-015-6 | Pass | `test_tc_015_6_changing_a_date_is_audited_with_the_old_date_the_new_date_and_the_person` |
| CLI-US-015 | TC-015-7 | Pass | `test_tc_015_7_an_attached_file_shows_the_main_files_date` |
| CLI-US-015 | TC-015-8 | Pass | `test_tc_015_8_a_reviewer_and_an_admin_can_each_enter_a_date` |
| CLI-US-016 | TC-016-1 | Pass | `test_tc_016_1_a_package_with_no_contract_date_is_labeled_undated` |
| CLI-US-016 | TC-016-2 | Pass | `test_tc_016_2_the_file_last_modified_date_is_not_used_as_the_contract_date` |
| CLI-US-016 | TC-016-3 | Pass | `test_tc_016_3_the_needs_date_filter_shows_only_undated_packages` |
| CLI-US-016 | TC-016-4 | Pass | `test_tc_016_4_an_undated_package_shows_date_unknown_in_the_age_column` |
| CLI-US-016 | TC-016-5 | Deferred to 1C | Review complete is CLI-US-047. Not run. |
| CLI-US-016 | TC-016-6 | Pass | `test_tc_016_6_adding_a_date_removes_the_undated_label_and_calculates_the_flag` |
| CLI-US-016 | TC-016-7 | Pass | `test_tc_016_7_a_reviewer_and_an_admin_can_see_the_undated_label_and_filter` |
| CLI-US-016 | TC-016-8 | Pass | `test_tc_016_8_there_is_no_action_that_sets_the_contract_date_from_the_upload_date` |
| CLI-US-017 | TC-017-1 | Pass | `test_tc_017_1_exactly_five_years_is_not_older` |
| CLI-US-017 | TC-017-2 | Pass | `test_tc_017_2_one_day_past_five_years_is_flagged` |
| CLI-US-017 | TC-017-3 | Pass | `test_tc_017_3_a_year_only_date_uses_december_31_and_the_monthly_job` |
| CLI-US-017 | TC-017-4 | Pass | `test_tc_017_4_editing_the_date_clears_the_flag_at_once` |
| CLI-US-017 | TC-017-5 | Pass | `test_tc_017_5_the_monthly_job_at_0005_et_on_the_1st_flags_what_crossed_since_the_last_run` |
| CLI-US-017 | TC-017-6 | Deferred to 1C | Counted-fees page is CLI-US-046. Not run. |
| CLI-US-017 | TC-017-7 | Pass | `test_tc_017_7_an_undated_package_shows_date_unknown_and_no_flag` |
| CLI-US-017 | TC-017-8 | Pass | `test_tc_017_8_an_attached_file_shows_the_main_files_flag_and_the_flag_is_read_only` |
| CLI-US-021 | TC-021-1 | Pass | `test_tc_021_1_remove_with_a_reason_hides_the_file_and_audits_the_reason` |
| CLI-US-021 | TC-021-2 | Pass | `test_tc_021_2_remove_without_a_reason_is_refused` |
| CLI-US-021 | TC-021-3 | Pass | `test_tc_021_3_removing_a_main_file_confirms_and_removes_its_attachments` |
| CLI-US-021 | TC-021-4 | Pass | `test_tc_021_4_restore_brings_the_file_back_with_its_tags_and_date` |
| CLI-US-021 | TC-021-5 | Deferred to 1C | Counted-fees page is CLI-US-046. Not run. |
| CLI-US-021 | TC-021-6 | Pass | `test_tc_021_6_a_reviewer_cannot_remove_a_file` |
| CLI-US-021 | TC-021-7 | Pass | `test_tc_021_7_restore_is_refused_when_an_active_file_has_the_same_checksum` |

BUG-038: on HTTPS, Flask-WTF requires a same-origin Referer after the form token matches. The page used to send `Referrer-Policy: no-referrer`, so the browser omitted that header and every sign-in was "Form expired". The token field was already accepted. `Referrer-Policy` is now `same-origin`. CSRF stays on, including the HTTPS same-origin check.

| BUG-038 | TC-038-1 | Pass | `test_tc_038_1_plain_form_with_wrong_password_is_not_form_expired` |
| BUG-038 | TC-038-2 | Pass | `test_tc_038_2_plain_form_with_the_right_password_opens_the_home_library` |
| BUG-038 | TC-038-3 | Pass | `test_tc_038_3_missing_or_wrong_token_and_a_cross_site_post_are_refused` |
| BUG-038 | TC-038-4 | Pass | `test_tc_038_4_a_token_from_a_lost_session_is_form_expired_until_reload` |
| BUG-038 | TC-038-5 | Pass | full suite, including `tests/test_us002_sign_in.py` |

# Release 1A acceptance criteria results (local, made-up data)

Run: `python -m pytest` from `fee-benchmark/` against local PostgreSQL 16, Dec 28, 2026.
249 passed, 2 skipped, 0 failed. The skipped tests are TC-027-2 and TC-027-7, deferred to Release 1B.
That count includes every Release 0A and 0B test.

| Story | TC | Result | Test |
|---|---|---|---|
| CLI-US-022 | TC-022-1 | Pass | `test_tc_022_1_seeding_once_creates_28_and_a_second_seed_keeps_28` |
| CLI-US-022 | TC-022-2 | Pass | `test_tc_022_2_admin_adds_per_vehicle_and_it_is_offered_on_a_fee` |
| CLI-US-022 | TC-022-3 | Pass | `test_tc_022_3_adding_per_hour_again_is_refused_already_exists` |
| CLI-US-022 | TC-022-4 | Pass | `test_tc_022_4_used_unit_basis_cannot_be_deleted_and_retire_hides_it_from_new_fees` |
| CLI-US-022 | TC-022-5 | Pass | `test_tc_022_5_reviewer_cannot_change_unit_bases_but_can_read` |
| CLI-US-022 | TC-022-6 | Pass | `test_tc_022_6_add_rename_and_retire_are_audited_with_old_and_new` |
| CLI-US-023 | TC-023-1 | Pass | `test_tc_023_1_seed_loads_71_fee_types_in_8_groups` |
| CLI-US-023 | TC-023-2 | Pass | `test_tc_023_2_running_seed_a_second_time_keeps_71` |
| CLI-US-023 | TC-023-3 | Pass | `test_tc_023_3_management_fee_and_transition_management_fee_are_separate` |
| CLI-US-023 | TC-023-4 | Pass | `test_tc_023_4_capital_project_fee_is_tiered_and_holds_no_tier_rows` |
| CLI-US-023 | TC-023-5 | Pass | `test_tc_023_5_no_seeded_fee_type_holds_a_dollar_amount_or_percentage` |
| CLI-US-023 | TC-023-6 | Pass | `test_tc_023_6_fee_types_page_shows_groups_in_template_order` |
| CLI-US-023 | TC-023-7 | Pass | `test_tc_023_7_reviewer_can_view_fee_types_and_cannot_edit` |
| CLI-US-023 | TC-023-8 | Pass | `test_tc_023_8_empty_group_name_stops_the_whole_seed` |
| CLI-US-024 | TC-024-1 | Pass | `test_tc_024_1_admin_adds_a_type_and_it_is_selectable_on_fees` |
| CLI-US-024 | TC-024-2 | Pass | `test_tc_024_2_adding_scans_with_spaces_is_refused` |
| CLI-US-024 | TC-024-3 | Pass | `test_tc_024_3_renaming_a_linked_type_updates_fees_and_keeps_the_link` |
| CLI-US-024 | TC-024-4 | Pass | `test_tc_024_4_retire_hides_a_type_from_choices_and_unretire_offers_it_again` |
| CLI-US-024 | TC-024-5 | Pass | `test_tc_024_5_admin_adds_a_group_and_a_type_can_go_in_it` |
| CLI-US-024 | TC-024-6 | Pass | `test_tc_024_6_moving_a_linked_type_keeps_fee_links` |
| CLI-US-024 | TC-024-7 | Pass | `test_tc_024_7_reviewer_add_type_returns_403` |
| CLI-US-024 | TC-024-8 | Pass | `test_tc_024_8_every_type_and_group_change_is_audited` |
| CLI-US-024 | TC-024-9 | Pass | `test_tc_024_9_rename_group_keeps_links_and_refuses_duplicate_names` |
| CLI-US-024 | TC-024-10 | Pass | `test_tc_024_10_retire_group_keeps_types_and_is_not_offered_for_new_types` |
| CLI-US-024 | TC-024-11 | Pass | `test_tc_024_11_reviewer_cannot_rename_or_retire_a_group` |
| CLI-US-025 | TC-025-1 | Pass | `test_tc_025_1_admin_adds_certified_mail_to_certified_mailings` |
| CLI-US-025 | TC-025-2 | Pass | `test_tc_025_2_same_alternate_name_on_a_second_type_is_refused` |
| CLI-US-025 | TC-025-3 | Pass | `test_tc_025_3_alternate_name_cannot_be_another_fee_type_name` |
| CLI-US-025 | TC-025-4 | Pass | `test_tc_025_4_normalized_duplicate_alternate_name_is_refused` |
| CLI-US-025 | TC-025-5 | Pass | `test_tc_025_5_removing_an_alternate_name_keeps_existing_fee_mapping` |
| CLI-US-025 | TC-025-6 | Pass | `test_tc_025_6_reviewer_cannot_add_an_alternate_name_but_can_view` |
| CLI-US-025 | TC-025-7 | Pass | `test_tc_025_7_add_and_remove_alternate_names_are_audited` |
| CLI-US-026 | TC-026-1 | Pass | `test_tc_026_1_new_fee_defaults_to_proposed_and_snapshot_matches` |
| CLI-US-026 | TC-026-2 | Pass | `test_tc_026_2_editing_a_fee_never_changes_the_as_read_snapshot` |
| CLI-US-026 | TC-026-3 | Pass | `test_tc_026_3_approved_without_fee_type_is_refused` |
| CLI-US-026 | TC-026-4 | Pass | `test_tc_026_4_approved_dollar_or_percentage_without_unit_basis_is_refused` |
| CLI-US-026 | TC-026-5 | Pass | `test_tc_026_5_overlapping_tiers_are_refused` |
| CLI-US-026 | TC-026-6 | Pass | `test_tc_026_6_negative_amount_is_refused` |
| CLI-US-026 | TC-026-7 | Pass | `test_tc_026_7_state_change_is_audited_with_actor_and_old_and_new` |
| CLI-US-026 | TC-026-8 | Pass | `test_tc_026_8_reviewer_delete_does_not_remove_the_fee` |
| CLI-US-027 | TC-027-1 | Pass | `test_tc_027_1_uploading_a_text_pdf_moves_uploaded_to_reading_to_read` |
| CLI-US-027 | TC-027-2 | Deferred to 1B | Fee extraction after Read. Not run. |
| CLI-US-027 | TC-027-3 | Pass | `test_tc_027_3_template_file_shows_not_applicable_and_no_fees` |
| CLI-US-027 | TC-027-4 | Pass | `test_tc_027_4_password_protected_pdf_fails_with_password_protected` |
| CLI-US-027 | TC-027-5 | Pass | `test_tc_027_5_failing_step_retries_three_times_two_minutes_apart` |
| CLI-US-027 | TC-027-6 | Pass | `test_tc_027_6_retry_restarts_from_reading_and_writes_an_audit_entry` |
| CLI-US-027 | TC-027-7 | Deferred to 1B | Extraction failure reporting. Not run. |
| CLI-US-027 | TC-027-8 | Pass | `test_tc_027_8_step_over_ten_minutes_fails_timed_out` |
| CLI-US-027 | TC-027-9 | Pass | `test_tc_027_9_reviewer_and_admin_can_retry` |
| CLI-US-027 | TC-027-10 | Pass | `test_tc_027_10_read_existing_files_queues_pre_1a_uploaded_rows` |
| CLI-US-027 | TC-027-11 | Pass | `test_tc_027_11_only_uploaded_files_are_queued` |
| CLI-US-027 | TC-027-12 | Pass | `test_tc_027_12_zero_uploaded_files_says_nothing_is_waiting` |
| CLI-US-027 | TC-027-13 | Pass | `test_tc_027_13_reviewer_cannot_read_existing_files` |
| CLI-US-028 | TC-028-1 | Pass | `test_tc_028_1_twelve_page_pdf_saves_pages_1_to_12` |
| CLI-US-028 | TC-028-2 | Pass | `test_tc_028_2_mixed_pdf_marks_text_and_needs_ocr` |
| CLI-US-028 | TC-028-3 | Pass | `test_tc_028_3_hundred_page_text_pdf_finishes_within_60_seconds` |
| CLI-US-028 | TC-028-4 | Pass | `test_tc_028_4_password_protected_pdf_fails` |
| CLI-US-028 | TC-028-5 | Pass | `test_tc_028_5_batch_with_one_damaged_pdf_and_two_good_files` |
| CLI-US-028 | TC-028-6 | Pass | `test_tc_028_6_logs_and_audit_contain_no_document_text` |
| CLI-US-028 | TC-028-7 | Pass | `test_tc_028_7_unauthenticated_page_text_returns_401` |
| CLI-US-029 | TC-029-1 | Pass | `test_tc_029_1_docx_table_keeps_4_rows_and_3_columns` |
| CLI-US-029 | TC-029-2 | Pass | `test_tc_029_2_docx_pdf_copy_exists_and_page_numbers_match` |
| CLI-US-029 | TC-029-3 | Pass | `test_tc_029_3_legacy_doc_matches_docx_text_and_table` |
| CLI-US-029 | TC-029-4 | Pass | `test_tc_029_4_tracked_changes_are_read_without_deleted_text` |
| CLI-US-029 | TC-029-5 | Pass | `test_tc_029_5_password_protected_docx_fails` |
| CLI-US-029 | TC-029-6 | Pass | `test_tc_029_6_corrupt_doc_fails` |
| CLI-US-029 | TC-029-7 | Pass | `test_tc_029_7_signed_in_users_can_open_word_text_and_anonymous_gets_401` |
| CLI-US-030 | TC-030-1 | Pass | `test_tc_030_1_three_sheets_with_one_hidden` |
| CLI-US-030 | TC-030-2 | Pass | `test_tc_030_2_formula_cells_store_the_saved_cached_result` |
| CLI-US-030 | TC-030-3 | Pass | `test_tc_030_3_merged_cells_keep_the_value_on_the_top_left` |
| CLI-US-030 | TC-030-4 | Pass | `test_tc_030_4_empty_workbook_fails_no_data_found` |
| CLI-US-030 | TC-030-5 | Pass | `test_tc_030_5_password_protected_xlsx_fails` |
| CLI-US-030 | TC-030-6 | Pass | `test_tc_030_6_sheet_table_view_shows_row_numbers` |
| CLI-US-030 | TC-030-7 | Pass | `test_tc_030_7_signed_in_users_can_open_sheets_and_anonymous_gets_401` |
| CLI-US-031 | TC-031-1 | Pass | `test_tc_031_1_five_page_clean_scan_has_at_least_95_percent_word_match` |
| CLI-US-031 | TC-031-2 | Pass | `test_tc_031_2_thirty_page_scan_finishes_within_10_minutes` |
| CLI-US-031 | TC-031-3 | Pass | `test_tc_031_3_rotated_pages_are_turned_upright_and_read` |
| CLI-US-031 | TC-031-4 | Pass | `test_tc_031_4_low_confidence_page_is_marked_low_quality` |
| CLI-US-031 | TC-031-5 | Pass | `test_tc_031_5_whole_file_under_100_characters_fails_no_text_after_ocr` |
| CLI-US-031 | TC-031-6 | Pass | `test_tc_031_6_handwriting_is_absent_and_page_is_low_quality` |
| CLI-US-031 | TC-031-7 | Pass | `test_tc_031_7_ocr_makes_zero_outside_network_calls` |
| CLI-US-031 | TC-031-8 | Pass | `test_tc_031_8_signed_in_users_can_open_ocr_text_and_anonymous_gets_401` |
| CLI-US-004 | TC-004-2 | Pass | `test_tc_004_2_reviewer_gets_403_on_every_1a_edit_route` |
| CLI-US-004 | TC-004-3 | Pass | `test_tc_004_3_admin_gets_success_on_the_same_1a_edit_routes` |
| CLI-US-004 | TC-004-6 | Pass | `test_tc_004_6_every_new_1a_route_declares_a_role` |
