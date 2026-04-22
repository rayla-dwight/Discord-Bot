# Refactor Changelog

## Step 1 – Query Service Extraction
- Created `relationship_query_service.py`
- Moved:
  - request lookup helpers
  - autocomplete backing logic
  - record listing + collapse logic
- Removed query logic from cogs

---

## Step 2 – Admin Service Extraction
- Created `relationship_admin_service.py`
- Moved:
  - admin relationship edit workflow
  - reset user history
  - approve/create/update flows
- Introduced structured result objects:
  - `AdminRelationshipUpdateResult`
  - `AdminRelationshipCreateResult`
  - `AdminRelationshipApproveResult`
  - `AdminDebugRelationshipResult`
  - `AdminActionResult`

---

## Step 3 – Decoupling AdminCog from RelationshipCog
- Removed:
  - `RelationshipCog` import from `admin_cog.py`
  - `_relationship_cog()` method
- Injected:
  - `RelationshipService`
  - `RelationshipQueryService`
  - `RelationshipAdminService`
- Replaced:
  - all `_run_relationship_*` methods to call services directly
- Rewired:
  - autocomplete → query service
  - picker helpers → query service
- Added:
  - `_chunk_message_lines` helper in `AdminCog`
  - temporary `_maybe_post_admin_relationship_announcement`

---

## Step 3 Fixes
- Fixed indentation bug (helper methods nested under `_sync_display_names`)
- Removed dead `_request_picker_rows` code
- Eliminated dependency on `_chunk_message_lines` from service layer

---

## Step 4 – RelationshipCog Decoupling (User-Side Controller Cleanup)

- Injected:
  - `RelationshipQueryService`
  - `RelationshipAdminService`
  into `RelationshipCog`

- Removed:
  - all query helper ownership from `relationship_cog.py`
  - legacy commented query helper implementations
  - admin-only workflows from `RelationshipCog`
  - `AdminConfirmResetUserView` (moved fully to admin domain)

- Replaced:
  - `_list_relationship_records(...)` → `relationship_queries.list_relationship_records(...)`
  - `_latest_request_id_for_user(...)` → `relationship_queries.latest_request_id_for_user(...)`
  - `_collect_request_ids_for_autocomplete(...)` → `relationship_queries.collect_request_ids_for_autocomplete(...)`
  - `_collapse_relationship_rows_for_view(...)` → moved to `relationship_query_service`
  - `_row_request_id(...)` → `relationship_queries._row_request_id(...)`
  - `_row_initiator_id(...)` → `relationship_queries._row_initiator_id(...)`

- Moved:
  - `_collapse_relationship_rows_for_view(...)` → `relationship_query_service.py`
  - `_row_initiator_id(...)` → `relationship_query_service.py`

- Preserved (intentionally):
  - `_run_relationship_action(...)` (public workflow controller)
  - `_create_relationship_request(...)`
  - dashboard lifecycle + persistence logic
  - all Discord UI view classes (temporary, pending extraction)

- Result:
  - `RelationshipCog` is no longer a secondary query or admin layer
  - Query logic is fully centralized in `RelationshipQueryService`
  - Admin logic is fully centralized in `RelationshipAdminService`
  - `RelationshipCog` now acts as a **pure user interaction/controller layer**

  ---

## Step 4 Fixes
- Corrected incorrect use of `_row_initiator_id(...)` where `_row_request_id(...)` was required
- Removed duplicate service imports
- Added missing runtime imports (`asyncio`, `datetime`, `io`)

---

## Current State
- `AdminCog` is fully decoupled from `RelationshipCog`
- `RelationshipCog` is fully decoupled from query and admin logic
- Services now act as the backend layer:
  - `RelationshipService` → core data + rules
  - `RelationshipQueryService` → read/query layer
  - `RelationshipAdminService` → admin workflows

- Cog responsibilities are now clearly separated:
  - `AdminCog` → admin orchestration
  - `RelationshipCog` → user interaction + UI orchestration

- Remaining work:
  - replace `_row_*` usage with structured query outputs (DTOs)
  - extract presenter/formatting logic
  - extract Discord UI views into dedicated modules
  - centralize announcement generation