# Refactor Migration Map

## Status Legend
- [x] Already extracted / complete
- [ ] Move now
- [~] Keep temporarily, refactor later
- [>] Future target / anticipated destination

## Purpose
This document maps concrete classes/functions from the current codebase into likely target modules.
It is meant to be used alongside `refactor_roadmap.txt` as the practical "what moves where" guide.

---

# 1. Relationship Cog Migration Map

## Source: `bot/cogs/relationship_cog.py`

---

## A. Keep in `relationship_cog.py` for now
These are command/controller entrypoints or temporary glue that can remain until deeper refactors land.

- [~] `RelationshipCog.relationship`
- [~] `RelationshipCog.relationship_dashboard`
- [~] `RelationshipCog.family_tree`
- [~] `RelationshipCog.on_ready`
- [~] `RelationshipCog.on_interaction`
- [~] `RelationshipCog.on_member_remove`
- [~] `RelationshipCog.cog_load`
- [~] `RelationshipCog.cog_unload`
- [~] `RelationshipCog._send_ephemeral`
- [~] `RelationshipCog._send_ephemeral_chunked`
- [~] `RelationshipCog._is_admin_user`
- [~] `RelationshipCog._send_admin_embed_response`

These should eventually become thinner wrappers around services/presenters/views.

---

## B. Move to `bot/services/relationship_query_service.py`
These are read/query/helper functions that both relationship and admin systems can share.

- [x] `RelationshipCog._collect_request_ids_for_autocomplete`
- [x] `RelationshipCog._latest_request_id_for_user`
- [x] `RelationshipCog._collapse_relationship_rows_for_view`
- [x] `RelationshipCog._row_request_id`
- [x] `RelationshipCog._row_initiator_id`
- [x] `RelationshipCog._list_relationship_records`

Potential additions as query helpers:
- [>] request picker option assembly
- [>] debug row assembly
- [>] type lookup helpers used by autocomplete and list commands

---

## C. Move to `bot/services/relationship_admin_service.py`
These are admin-only relationship workflows and should not stay in the cog.

- [x] `RelationshipCog._admin_relationship_edit`
- [x] `RelationshipCog._admin_relationship_reset_user`
- [x] `RelationshipCog._admin_relationship_update_attribute`
- [x] `RelationshipCog._admin_relationship_create_for_users`
- [x] `RelationshipCog._admin_relationship_approve_for_user`

Conditional / partial extraction:
- [x] `RelationshipCog._admin_debug_relationship`
  Move data retrieval/orchestration into service, keep Discord response layer in cog or presenter.

Likely stay out of admin service:
- [~] `RelationshipCog._admin_relationship_type_management_disabled`
- [~] `RelationshipCog._admin_updates_channel_set`
- [~] `RelationshipCog._admin_dashboard_channel_set`

Likely move to query service or keep as thin wrappers:
- [~] `RelationshipCog._admin_relationship_type_list`
- [~] `RelationshipCog._admin_relationship_type_autocomplete`
- [~] `RelationshipCog._admin_request_id_autocomplete`

---

## D. Move to `bot/services/relationship_workflow_service.py`
These are core relationship creation/action workflows and should eventually live outside the cog.

- [>] `RelationshipCog._handle_relationship_create_with_type`
- [>] `RelationshipCog._run_relationship_action`
- [>] `RelationshipCog._create_relationship_request`
- [>] `RelationshipCog._post_relationship_request_message`

These are not just presentation—they are domain orchestration.

---

## E. Move to `bot/services/relationship_dashboard_service.py`
These are dashboard-specific lifecycle/message management helpers.

- [>] `RelationshipCog._is_dashboard_channel`
- [>] `RelationshipCog._resolve_dashboard_channel`
- [>] `RelationshipCog._find_existing_dashboard_message`
- [>] `RelationshipCog._rehydrate_dashboard_message`
- [>] `RelationshipCog._persist_dashboard_message_id`

---

## F. Move to `bot/services/relationship_announcement_service.py`
These are announcement/report side-effect handlers and message generation entrypoints.

- [>] `RelationshipCog._post_relationship_update`
- [>] `RelationshipCog._post_relationship_report`
- [>] `RelationshipCog._maybe_post_admin_relationship_announcement`
- [>] `RelationshipCog._should_post_relationship_announcement`

---

## G. Move to `bot/presenters/relationship_formatters.py`
These are pure formatting helpers and should not live in the cog.

- [ ] `RelationshipCog._format_timestamp`
- [ ] `RelationshipCog._format_metadata`
- [ ] `RelationshipCog._chunk_message_lines`
- [ ] `RelationshipCog._format_relationship_summary_line`
- [ ] `RelationshipCog._format_relationship_record_debug_lines`
- [ ] `RelationshipCog._format_relationship_card_line`
- [ ] `RelationshipCog._slice_relationship_page`
- [ ] `RelationshipCog._build_relationship_view_entry_lines`
- [ ] `RelationshipCog._build_relationship_view_lines`
- [ ] `RelationshipCog._format_user_prompt_lines`

---

## H. Move to `bot/presenters/relationship_embeds.py`
These are embed builders / UI response builders.

- [ ] `RelationshipCog._build_admin_dashboard_embed`
- [ ] `RelationshipCog._build_admin_action_guidance_text`
- [ ] `RelationshipCog._build_dashboard_embed`

Potential additional split:
- [>] admin-specific embed helpers into `admin_presenters.py`

---

## I. Move to `bot/presenters/relationship_announcements.py`
These are text/template generation helpers for relationship announcements.

- [>] `RelationshipCog._generate_relationship_announcement`
- [>] `RelationshipCog._get_custom_template`
- [>] `RelationshipCog._format_template`
- [>] `RelationshipCog._generate_creation_announcement`
- [>] `RelationshipCog._generate_ending_announcement`
- [>] `RelationshipCog._generate_member_left_announcement`

Helper:
- [>] `_SafeTemplateValues`

---

## J. Move to `bot/services/relationship_type_service.py` or `relationship_query_service.py`
These are type/config-related helpers.

- [>] `RelationshipCog._default_creatable_relationship_type`
- [>] `RelationshipCog._relationship_type_config_for_display`
- [>] `RelationshipCog._relationship_type_config`
- [>] `RelationshipCog._relationship_type_config_flag`
- [>] `RelationshipCog._reverse_relationship_display_name`

Potentially also:
- [>] `RelationshipCog._relationship_display_name`

---

## K. Move to `bot/services/relationship_visibility_service.py` or keep in formatter/presenter layer
These control display filtering/visibility.

- [>] `RelationshipCog._should_show_relationship_in_view`

This one depends on whether visibility rules are domain policy or UI filtering.

---

## L. Move to `bot/views/relationship_views.py`
All of these UI classes should leave the cog file.

- [ ] `RelationshipActionModal`
- [ ] `RelationshipGuidedFlowView`
- [ ] `RelationshipActionSelect`
- [ ] `RelationshipRequestActionView`
- [ ] `RelationshipDashboardView`
- [ ] `RelationshipViewPagination`
- [ ] `RelationshipViewFilterSelect`
- [ ] `RelationshipActionUserSelect`
- [ ] `RelationshipActionUserSelectView`
- [ ] `RelationshipCreateTypeSelect`
- [ ] `RelationshipCreateTypeSelectView`
- [ ] `RelationshipCreateRoleSelect`
- [ ] `RelationshipCreateRoleSelectView`
- [ ] `AdminConfirmResetUserView`

Note:
`AdminConfirmResetUserView` may eventually belong in `bot/views/admin_confirm_views.py`, but moving it out of the cog file is the first win.

---

## M. Likely leave in cog or small helper
These are simple configuration/policy helpers for now.

- [~] `RelationshipCog.__init__`
- [~] `RelationshipCog._get_required_roles`
- [~] `RelationshipCog._run_periodic_expired_relationship_cleanup`

That cleanup loop may later move into a scheduled/background task service.

---

# 2. Admin Cog Migration Map

## Source: `bot/cogs/admin_cog.py`

---

## A. Keep in `admin_cog.py`
These are clearly top-level admin/moderator command routing functions or generic admin behavior.

- [~] `AdminCog.admin_help`
- [~] `AdminCog.moderator_help`
- [~] `AdminCog.admin_restart`
- [~] `AdminCog.config_view`
- [~] `AdminCog.config_set`
- [~] `AdminCog._send_ephemeral`
- [~] `AdminCog._is_admin_user`
- [~] `AdminCog._is_moderator_user`
- [~] `AdminCog._deny_if_not_admin`
- [~] `AdminCog._deny_if_not_moderator`

These may thin out later, but they belong here conceptually.

---

## B. Move relationship moderation commands into `bot/cogs/admin_relationship_cog.py`
These are relationship-specific moderator/admin commands and should eventually leave the broader admin cog.

- [>] `AdminCog.relationship_create`
- [>] `AdminCog.relationship_guide`
- [>] `AdminCog.relationship_approve`
- [>] `AdminCog.relationship_request_view`
- [>] `AdminCog.relationship_request_update`
- [>] `AdminCog.relationship_user_view`
- [>] `AdminCog.relationship_user_clear_history`
- [>] `AdminCog.relationship_type_list`

Supporting orchestration methods that should move with them:
- [>] `AdminCog._run_relationship_create`
- [>] `AdminCog._run_relationship_request_view`
- [>] `AdminCog._run_relationship_approve`
- [>] `AdminCog._run_relationship_request_update`
- [>] `AdminCog._run_relationship_type_list`
- [>] `AdminCog._run_relationship_history_reset`
- [>] `AdminCog._confirm_clear_relationship_history_prompt`

---

## C. Replace with calls into `relationship_query_service.py`
These are shared relationship read/query helpers and should not remain private admin-cog logic.

- [x] `AdminCog._request_picker_rows`
- [x] `AdminCog._guided_request_picker_options`
- [x] `AdminCog._request_participant_for_action`

Autocomplete backing logic:
- [x] `AdminCog._relationship_type_autocomplete` (data lookup portion)
- [x] `AdminCog._request_id_autocomplete` (data lookup portion)

Keep in cog as thin callback wrappers:
- [~] `AdminCog._relationship_type_autocomplete`
- [~] `AdminCog._request_id_autocomplete`

---

## D. Move to shared identity helper/service
These should not be private admin-cog helpers if both subsystems need them.

- [>] `AdminCog._sync_display_names`

Suggested destination:
- `bot/services/relationship_identity_service.py`
or
- `bot/utils/identity.py`

---

## E. Move generic confirmation UI into `bot/views/admin_confirm_views.py`
- [ ] `AdminActionConfirmView`

This is generic enough to be reused beyond just one cog.

---

## F. Move admin relationship guide/picker/update UI into `bot/views/admin_relationship_views.py`
- [ ] `AdminRelationshipGuideView`
- [ ] `AdminRelationshipUserPicker`
- [ ] `AdminRelationshipUserPickerView`
- [ ] `AdminRelationshipRequestUpdateView`
- [ ] `AdminRelationshipSpecificRequestUpdateView`
- [ ] `AdminRelationshipRequestPicker`
- [ ] `AdminRelationshipRequestPickerView`

These are the clearest UI-only extractions in `admin_cog.py`.

---

## G. Move restart-specific logic into restart service / restart cog support layer
These may already be partly separated, but the target boundary should be explicit.

- [>] `AdminCog._confirm_admin_restart`
- [>] `AdminCog._announce_restart`
- [>] `AdminCog._shutdown_bot`

These should eventually delegate heavily to:
- `restart_service.py`
- `restart_cog.py`
- shared shutdown helper(s)

---

## H. Keep config-related helpers together, but consider a presenter/service split later
These are coherent as a config/admin subsystem, even if they eventually deserve their own presenter/service extraction.

- [~] `AdminCog.get_overrides`
- [~] `AdminCog.get_current_value`
- [~] `AdminCog._remaining_cooldown`
- [~] `AdminCog._mark_cooldown`
- [~] `AdminCog._format_cooldown_seconds`
- [~] `AdminCog._config_category_choices`
- [~] `AdminCog._config_impact_summary`
- [~] `AdminCog._config_categories_for_key`
- [~] `AdminCog._build_config_view_embed`
- [~] `AdminCog._config_category_autocomplete`
- [~] `AdminCog._config_key_autocomplete`

Potential future destination:
- `admin_config_presenter.py`
- `admin_config_service.py`

---

## I. Remove direct cog coupling
This should not survive the refactor.

- [ ] `AdminCog._relationship_cog`

This method exists only because `AdminCog` currently reaches into `RelationshipCog`.
It should disappear once shared service/query layers are in place.

---

# 3. Cross-Cutting Extraction Targets

## A. `bot/services/relationship_admin_service.py`
Initial high-value contents:
- [ ] admin request update workflow
- [ ] admin reset-user workflow
- [ ] admin force-create workflow
- [ ] admin force-approve workflow
- [ ] admin attribute update workflow
- [ ] admin debug request retrieval/orchestration

---

## B. `bot/services/relationship_query_service.py`
High-value shared contents:
- [x] request picker rows
- [x] guided request picker options
- [x] request participant lookup
- [x] request ID lookup / autocomplete backing
- [x] latest request lookup
- [x] relationship record listing / collapse
- [>] relationship type listing / matching
- [>] debug data assembly

---

## C. `bot/services/relationship_identity_service.py`
Likely contents:
- [>] display name syncing
- [>] mention/fallback display name helpers
- [>] user ID -> name resolution

Potential sources:
- `AdminCog._sync_display_names`
- `RelationshipCog._relationship_display_name`

---

## D. `bot/views/`
Planned view modules:
- [ ] `bot/views/relationship_views.py`
- [ ] `bot/views/admin_relationship_views.py`
- [ ] `bot/views/admin_confirm_views.py`

---

## E. `bot/presenters/`
Planned presenter modules:
- [ ] `bot/presenters/relationship_formatters.py`
- [ ] `bot/presenters/relationship_embeds.py`
- [ ] `bot/presenters/relationship_announcements.py`

---

# 4. First Concrete Refactor Sequence Using This Map

## Step 1
- [x] Create `relationship_query_service.py`
- [x] Move shared request/query helpers there

## Step 2
- [ ] Create `relationship_admin_service.py`
- [ ] Move `_admin_relationship_edit`
- [ ] Move `_admin_relationship_reset_user`

## Step 3
- [ ] Remove `AdminCog._relationship_cog`
- [ ] Replace `AdminCog -> RelationshipCog` calls with service/query calls

## Step 4
- [ ] Move relationship/admin view classes into `bot/views/...`

## Step 5
- [ ] Move formatting/embed/announcement generation into `bot/presenters/...`

## Step 6
- [>] Split relationship moderation commands into `admin_relationship_cog.py`

---

# 5. Guardrails

- Do not move Discord interaction response formatting into services.
- Do not let services depend on cogs.
- Do not dump every helper into `relationship_admin_service.py` just because admin uses it.
- Prefer:
  - read/query helpers -> query service
  - mutation/orchestration -> admin/workflow service
  - embeds/text lines -> presenters
  - buttons/selects/modals/views -> view modules
- Temporary thin wrappers in cogs are acceptable during transition.

---

# 6. Current Highest-Priority Removals from God Files

## Remove from `relationship_cog.py` first
1. [ ] admin mutation workflows
2. [ ] query helpers already shared with admin
3. [ ] UI view classes
4. [ ] formatting/announcement builders

## Remove from `admin_cog.py` first
1. [ ] direct dependency on `RelationshipCog`
2. [ ] relationship query helpers
3. [ ] relationship view/update picker classes
4. [ ] relationship-specific moderator commands into a dedicated cog
