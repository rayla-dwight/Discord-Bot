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

- Created `bot/views` package for UI layer organization
- Added:
  - `bot/views/relationship_views.py`
  - `bot/views/admin_views.py`
  - `bot/views/__init__.py`

- Extracted all relationship UI classes from `relationship_cog.py` into `relationship_views.py`:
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

- Extracted all admin UI classes from `admin_cog.py` into `admin_views.py`:
  - `AdminActionConfirmView`
  - `AdminRelationshipGuideView`
  - `AdminRelationshipUserPicker`
  - `AdminRelationshipUserPickerView`
  - `AdminRelationshipRequestUpdateView`
  - `AdminRelationshipSpecificRequestUpdateView`
  - `AdminRelationshipRequestPicker`
  - `AdminRelationshipRequestPickerView`

- Updated both cogs to import view classes from `bot.views` instead of defining them inline

- Preserved all constructor signatures and callback behavior for views
- Preserved all interaction flows and UI state handling

- Introduced TYPE_CHECKING pattern for:
  - `RelationshipCog`
  - `AdminCog`
  to avoid circular imports between views and cogs

- Moved UI dependencies into view layer:
  - `send_managed_ephemeral`
  - UI constants (`EMBED_COLORS`, `RELATIONSHIP_VIEW_PAGE_SIZE`, `RELATIONSHIP_VIEW_FILTERS`, `EMOJIS`)

- Result:
  - Removed UI class definitions from both cogs
  - Significantly reduced file size and cognitive load in:
    - `relationship_cog.py`
    - `admin_cog.py`
  - Established clear UI layer boundary separate from:
    - cog orchestration
    - service logic
    - presenter formatting

---

## Step 6 Notes

- Views still depend on their respective cogs (`self.cog`)
- Views still access protected cog methods (`_methods`)
  → accepted transitional state for this step

- No behavioral refactoring performed
  → this step is strictly structural

- UI layer is now isolated but not yet decoupled

---

## Step 6 Fixes

- Added missing constant imports in `relationship_views.py`
  - `EMBED_COLORS`
  - `RELATIONSHIP_VIEW_PAGE_SIZE`
  - `RELATIONSHIP_VIEW_FILTERS`
  - `EMOJIS`

- Resolved missing `AdminCog` and `RelationshipCog` references using `TYPE_CHECKING`

- Cleaned up unused UI-related imports in both cogs after extraction

---

## Step 7 – View Handler Boundary (UI Decoupling)

- Created `bot/handlers` package for UI handler layer
- Added:
  - `bot/handlers/relationship_view_handler.py`
  - `bot/handlers/admin_view_handler.py`
  - `bot/handlers/__init__.py`

- Introduced handler layer as the single interface between views and application logic

- Added public wrapper methods to `RelationshipCog`:
  - `send_ephemeral_response`
  - `send_ephemeral_chunked_response`
  - `handle_relationship_action`
  - `create_relationship_request`
  - `cache_relationship_display_name`

- Added public wrapper methods to `AdminCog`:
  - `send_ephemeral_response`
  - `cache_relationship_display_names`
  - `handle_relationship_request_view`
  - `handle_relationship_request_approve`
  - `handle_relationship_request_update`
  - `prompt_clear_relationship_history`
  - `get_request_participant_for_action`

- Replaced all protected `_method` calls in views with public cog methods

- Migrated all relationship views to use `RelationshipViewHandler`:
  - Updated constructors to accept `handler` instead of `cog`
  - Replaced all `self.cog.*` usage with `self.handler.*`
  - Routed all service, query, presenter, and bot access through handler methods

- Migrated all admin views to use `AdminViewHandler`:
  - Updated constructors to accept `handler` instead of `cog`
  - Replaced all `self.cog.*` usage with `self.handler.*`
  - Routed all admin workflows through handler methods

- Added handler passthrough methods for:
  - relationship service access
  - relationship query layer access
  - presenter formatting methods
  - bot user retrieval
  - internal relationship type and display name lookups

- Updated all view-to-view instantiations to pass `handler` instead of `cog`

- Result:
  - Removed all direct `self.cog` references from `bot/views`
  - Established a strict UI boundary:
    - views interact only with handler interfaces
  - Isolated UI layer from:
    - cog internals
    - service structure
    - presenter implementation
  - Enabled future refactoring without modifying view layer

---

## Step 7 Notes

- Handlers currently delegate to cog public methods (bridge layer)
- Business logic still resides in:
  - `RelationshipCog`
  - `AdminCog`
- No logic was moved into handlers during this step
  → this step focuses on boundary enforcement only

- Handler layer now acts as:
  - facade over services, queries, presenter, and bot access
  - controlled API surface for UI interactions

---

## Step 7 Fixes

- Added missing handler passthroughs for:
  - relationship service access (`get_relationship_display_name`, `get_user_display_name`, etc.)
  - relationship query mapping (`to_relationship_record_views`)
  - presenter formatting (`slice_relationship_page`, `build_relationship_view_entry_lines`)
  - bot user lookup (`get_user`)

- Corrected remaining direct access patterns:
  - `self.cog.relationship_service.*`
  - `self.cog.relationship_queries.*`
  - `self.cog.presenter.*`
  - `self.cog.bot.*`

- Ensured all nested view instantiations pass `handler` consistently

---

## Step 7.1 – Handler/View Migration Stabilization

- Performed a focused stabilization pass after the Step 7 handler-boundary migration
- Fixed remaining migration seams that prevented reliable compile/runtime preparation
- Confirmed the goal of this pass was stabilization only, not additional architecture migration

### Patched

- Added missing `row_ids` support to `RelationshipRecordView`
  - fixes DTO construction from collapsed relationship rows
  - supports presenter/view formatting that needs grouped row IDs

- Fixed admin view constructor mismatches
  - updated remaining admin picker/view construction from `cog=` to `handler=`
  - aligned extracted admin views with `AdminViewHandler`

- Added missing admin handler passthrough:
  - `guided_request_picker_options()`

- Fixed admin request picker wiring
  - replaced stale direct cog picker-option access with handler access
  - corrected migration typos in admin request update/view callbacks

- Fixed relationship view migration issues
  - corrected handler type annotation typo
  - fixed modal display-name caching variable mismatch
  - aligned relationship view calls with handler-owned access paths

- Fixed relationship handler method signatures
  - updated pagination slicing passthrough to match view call sites
  - updated relationship entry-line formatting passthrough to match presenter/view expectations

- Fixed presenter/embed integration seams
  - corrected dashboard embed builder usage after presenter/embed separation
  - removed stale/mismatched embed builder references introduced during extraction
  - ensured dashboard embed construction routes through `EmbedBuilder`

- Fixed cog-to-view construction call sites
  - updated remaining relationship/admin cog view instantiations to pass handlers consistently
  - reduced stale `cog=self` usage after handler migration

### Verified

- Local source compilation completed successfully after patches
- Ubuntu VM staging environment was prepared far enough to confirm:
  - repo clone works
  - virtual environment works
  - editable install works from `pyproject.toml`
  - project entrypoint is `python -m bot.main`
  - runtime configuration is environment/override-file based

### Deferred Runtime Testing

Runtime boot testing has not started yet.

Saved next staging test step:
1. create `runtime_overrides.local.json` on the Ubuntu VM
2. use a test bot token and private server/channel IDs
3. confirm `.gitignore` excludes local secrets and SQLite runtime files
4. run:

   ```bash
   python -m compileall -q .

---

## Current State

- `AdminCog` is fully decoupled from `RelationshipCog`
- `RelationshipCog` is fully decoupled from query and admin logic ownership

- Services now act as the backend layer:
  - `RelationshipService` → core relationship rules and mutations
  - `RelationshipQueryService` → read/query layer + DTO mapping
  - `RelationshipAdminService` → admin/moderator workflows

- Cog responsibilities are clearly separated:
  - `AdminCog` → admin orchestration and moderation entrypoints
  - `RelationshipCog` → user interaction, dashboard orchestration, and user-facing relationship workflows

- Completed architecture milestones:
  - removed cross-cog dependency between `AdminCog` and `RelationshipCog`
  - centralized query logic into `RelationshipQueryService`
  - centralized admin workflows into `RelationshipAdminService`
  - introduced read-model / DTO boundaries for formatter-heavy relationship display paths
  - presenter separation for relationship formatting and embed-building logic
  - extracted all UI/view classes into dedicated modules:
    - `bot/views/relationship_views.py`
    - `bot/views/admin_views.py`
  - introduced handler layer for UI interaction:
    - `bot/handlers/relationship_view_handler.py`
    - `bot/handlers/admin_view_handler.py`

- UI layer is now fully decoupled from cog implementations:
  - views no longer reference `self.cog`
  - views interact exclusively through handler interfaces

- Remaining architectural gaps:
  - handlers currently delegate to cog methods (bridge layer still present)
  - business logic is still centralized in cogs
  - handler layer not yet fully service-driven

- Next focus:
  - move orchestration logic from cogs into handlers
  - route handler operations directly to service layer
  - further reduce cog responsibilities to command entrypoints only
  - continue isolating presenter and formatting responsibilities