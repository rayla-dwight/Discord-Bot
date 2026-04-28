# Refactor Changelog

## Step 1 – Query Service Extraction
- Created `relationship_query_service.py`
- Moved:
  - request lookup helpers
  - autocomplete backing logic
  - record listing + collapse logic
- Removed query logic from cogs

---

## Step 1.2 – Admin Service Extraction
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

## Step 2 – Decoupling AdminCog from RelationshipCog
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

## Step 2 Fixes
- Fixed indentation bug (helper methods nested under `_sync_display_names`)
- Removed dead `_request_picker_rows` code
- Eliminated dependency on `_chunk_message_lines` from service layer

---

## Step 3 – RelationshipCog Decoupling (User-Side Controller Cleanup)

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

## Step 3 Fixes
- Corrected incorrect use of `_row_initiator_id(...)` where `_row_request_id(...)` was required
- Removed duplicate service imports
- Added missing runtime imports (`asyncio`, `datetime`, `io`)

---

## Step 4 – Relationship Read Models / DTO Layer
- Introduced typed relationship read models in `relationship_query_service.py`
- Added mapping helpers to convert raw relationship rows into stable query-layer DTOs
- Replaced formatter-heavy `RelationshipCog` paths to consume DTOs instead of raw row objects
- Updated:
  - relationship summary formatting
  - relationship debug formatting
  - relationship card formatting
  - relationship view entry building
  - relationship view line building
  - user prompt line building
- Updated pagination flow so view rendering converts `page_rows` into DTO-backed records before formatting
- Removed most direct dependence on:
  - `getattr(row, ...)`
  - `_row_request_id(...)`
  - `_row_initiator_id(...)`
  inside formatting-oriented cog logic
- Fixed Step 5 follow-up issues:
  - imported `RelationshipRecordView` into `relationship_cog.py`
  - restored chunked ephemeral helper import
  - corrected datetime import/runtime usage
- Result:
  - storage-shaped data no longer leaks into the main formatting layer
  - query layer now owns shape translation
  - `RelationshipCog` consumes stable read models for user-facing relationship display paths

---

## Step 4 Fixes
- Fixed missing import for `send_managed_ephemeral_chunks` used in chunked response helper
- Corrected datetime usage by aligning import (`from datetime import datetime`) with `fromisoformat` calls
- Added missing import for `RelationshipRecordView` in `relationship_cog.py`
- Removed duplicate service imports in `relationship_cog.py`
- Corrected incorrect usage of `_row_initiator_id(...)` where `_row_request_id(...)` was required

---

## Step 5 – Relationship Read Models / DTO Layer
- Introduced typed relationship read models in `relationship_query_service.py`
- Added mapping helpers to convert raw relationship rows into stable DTOs for cog consumption
- Added `RelationshipRecordView` as the primary read model for user-facing relationship display paths
- Moved storage-shape translation into the query layer instead of leaving it in `RelationshipCog`
- Updated formatter-heavy `RelationshipCog` paths to consume DTOs instead of raw row objects
- Updated:
  - relationship summary formatting
  - relationship debug formatting
  - relationship card formatting
  - relationship view entry building
  - relationship view line building
  - user prompt line building
- Updated pagination flow so view rendering converts `page_rows` into DTO-backed records before formatting
- Reduced direct dependence on:
  - `getattr(row, ...)`
  - `_row_request_id(...)`
  - `_row_initiator_id(...)`
  inside user-facing formatting logic
- Result:
  - storage-shaped data no longer leaks into the main formatting layer
  - query layer now owns row-to-view-model translation
  - `RelationshipCog` consumes stable read models for primary user-facing relationship display paths

  ---

## Step 5 Fixes
- Added missing import for `RelationshipRecordView` in `relationship_cog.py`
- Restored missing `send_managed_ephemeral_chunks` import used by chunked response helper
- Corrected datetime import/runtime usage so timestamp formatting works properly
- Removed duplicate service imports in `relationship_cog.py`
- Corrected incorrect usage of `_row_initiator_id(...)` where `_row_request_id(...)` was required
- Updated remaining formatter call sites to use presenter-facing method names after presenter renaming

---

## Step 6 – View Layer Extraction (Relationship UI Decoupling)

### Overview
Initiated Phase 2 Step 6 by extracting all Discord UI view and modal classes from `relationship_cog.py` into a dedicated `bot.views` module. This reduces file size, improves separation of concerns, and establishes a clear boundary between interaction logic and UI components.

### Changes
- Created new module:
  - `bot/views/relationship_views.py`
  - `bot/views/__init__.py`

- Moved the following classes out of `relationship_cog.py`:
  - `RelationshipActionModal`
  - `RelationshipGuidedFlowView`
  - `RelationshipActionSelect`
  - `RelationshipRequestActionView`
  - `RelationshipDashboardView`
  - `RelationshipViewPagination`
  - `RelationshipViewFilterSelect`
  - `RelationshipActionUserSelect`
  - `RelationshipActionUserSelectView`
  - `RelationshipCreateTypeSelect`
  - `RelationshipCreateTypeSelectView`
  - `RelationshipCreateRoleSelect`
  - `RelationshipCreateRoleSelectView`
- Updated `relationship_cog.py` to import views from:
  ```python
  from bot.views.relationship_views import (...)
- Preserved all existing behavior and method signatures (no functional changes)

### DesignNotes
- Views currently retain a reference to RelationshipCog (cog parameter)
  → This is intentional for incremental refactoring and will be addressed in a later phase
- No logic was rewritten during this step
  → This was a pure structural refactor to reduce risk
- This extraction establishes the foundation for:
  - Presenter-driven UI rendering
  - Future dependency injection into views
  - Full decoupling of UI from cog logic

### Impact
- Reduced size and complexity of relationship_cog.py
- Improved readability and maintainability
- Clear separation between:
  - Command/control logic (Cog)
  - Presentation (Presenter)
  - UI interaction layer (Views)

---

## Current State
- `AdminCog` is fully decoupled from `RelationshipCog`
- `RelationshipCog` is fully decoupled from query and admin logic ownership
- Services now act as the backend layer:
  - `RelationshipService` → core relationship rules and mutations
  - `RelationshipQueryService` → read/query layer + DTO mapping
  - `RelationshipAdminService` → admin/moderator workflows

- Cog responsibilities are now clearly separated:
  - `AdminCog` → admin orchestration and moderation entrypoints
  - `RelationshipCog` → user interaction, dashboard orchestration, and user-facing relationship workflows

- Completed architecture milestones:
  - removed cross-cog dependency between `AdminCog` and `RelationshipCog`
  - centralized query logic into `RelationshipQueryService`
  - centralized admin workflows into `RelationshipAdminService`
  - introduced read-model / DTO boundaries for formatter-heavy relationship display paths
  - presenter separation for relationship formatting and embed-building logic

- In progress:
  - Relationship views extracted
  - Admin views still embedded

- Remaining work:
  - Extract remaining UI classes from admin_cog into bot/views/admin_views
  - Begin decoupling views from direct cog dependency
  - continue shrinking cog files toward single-responsibility boundaries
  - centralize relationship announcement generation and posting flows
  - replace remaining raw-row usage in non-formatter/controller-side edge paths where useful