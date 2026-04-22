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

## Current State
- `AdminCog` is fully decoupled from `RelationshipCog`
- Services now act as the backend layer
- Remaining work:
  - refactor `relationship_cog.py`
  - extract presenters
  - extract views
  - centralize announcements