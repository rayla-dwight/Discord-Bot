# Refactor Roadmap

## Status Legend
- [x] Complete
- [ ] Planned
- [~] In Progress
- [>] Anticipated / Next Wave

## Goal
Restructure the Discord bot so that:
- cogs are thin controllers
- shared logic is extracted into services/query layers/presenters
- admin and relationship systems are loosely coupled
- Discord-specific UI glue is separated from domain logic
- the project becomes easier to maintain, test, and extend

---

## Phase 1: Immediate Decoupling and Shared Read Logic

### 1. Create `relationship_query_service.py`
**Status:** [x] Complete

**Purpose:**
Extract shared relationship read/query logic so both `relationship_cog.py` and `admin_cog.py` can depend on the same lower-level query layer instead of duplicating lookups or reaching into each other.

**Scope:**
- request picker row retrieval
- guided request picker options
- participant/request lookup helpers
- request ID collection for autocomplete
- latest request lookup by user
- list/collapse relationship records for view/debug use

**Outcome:**
- shared read-model/query logic now has a home
- reduces duplication
- prepares the codebase for cleaner separation between cogs and services

---

### 2. Create `relationship_admin_service.py`
**Status:** [x] Complete

**Purpose:**
Move admin-only relationship mutation/orchestration logic out of cogs and into a dedicated admin service layer.

**Initial extraction targets:**
- `_admin_relationship_edit`
- `_admin_relationship_reset_user`

**Likely responsibilities:**
- resolve request IDs from direct IDs or user pairs
- validate admin relationship update inputs
- perform admin update/reset actions
- return structured results to the cog
- centralize admin-only relationship workflows

**Important boundary:**
This service should own business/domain operations, not Discord embed building or interaction response handling.

**Expected outcome:**
- `admin_cog.py` and/or future `admin_relationship_cog.py` stop owning mutation workflows directly
- relationship admin operations become reusable and testable

---

### 3. Replace `AdminCog -> RelationshipCog` calls with service calls
**Status:** [x] Complete

**Purpose:**
Eliminate the tight coupling where `AdminCog` reaches into `RelationshipCog` private helpers to perform actual work.

**Current problem:**
- one cog is effectively acting as another cog's backend
- private helper coupling is brittle
- testing and future refactors become harder

**Refactor target:**
Change this pattern:
- `AdminCog -> RelationshipCog private helper -> RelationshipService`

Into this pattern:
- `AdminCog -> RelationshipAdminService / RelationshipQueryService`

**Expected outcome:**
- cogs depend downward on services
- services do not depend on cogs
- admin and relationship functionality become properly layered

---

### 4. Introduce relationship read models / DTOs between query layer and cog
**Status:** [x] Complete

**Purpose:**
Stop passing raw relationship row objects and private row-helper lookups directly through `RelationshipCog`, presenters, and future UI modules.

**Problem this solves:**
Right now, even after query/admin decoupling, the cog still depends on row-shaped objects and helper access like:
- `getattr(row, "subject_id", None)`
- `getattr(row, "object_id", None)`
- `relationship_queries._row_request_id(row)`
- `relationship_queries._row_initiator_id(row)`

That means the controller layer still knows too much about storage shape and metadata layout.

**What to introduce:**
Create small typed read models in `relationship_query_service.py`, starting with a core view model such as:

- `RelationshipRecordView`
  - `row_id`
  - `request_id`
  - `initiator_id`
  - `subject_id`
  - `object_id`
  - `relationship_type`
  - `status`
  - `created_at`
  - `confirmed_at`
  - `metadata`

Optionally later:
- `RelationshipSummaryView`
- `RelationshipDebugView`
- `RelationshipPromptView`

**Implementation approach:**
- Add dataclass(es) to `relationship_query_service.py`
- Add mapper helpers like:
  - `to_relationship_record_view(row)`
  - `to_relationship_record_views(rows)`
- Update the highest-friction `RelationshipCog` paths first:
  - relationship summary/debug line builders
  - relationship view entry builders
  - prompt generation helpers
  - report/update formatting paths

**Rules for this step:**
- Do not refactor presenters yet
- Do not move UI/view classes yet
- Do not redesign service ownership
- Only replace raw row access with stable typed read models

**Expected outcome:**
- `RelationshipCog` stops depending on raw storage-shaped objects
- `_row_*` helper usage can be removed from cog/controller code
- future presenter extraction becomes cleaner and safer
- future UI extraction stops spreading raw row logic into more files

## Phase 2: Presentation and UI Separation

### 5. Move formatting/embed generation into presenters
**Status:** [x] Complete

**Purpose:**
Remove response formatting, embed construction, and display-line generation from giant cog files.

**Likely extraction targets:**
- relationship summary line formatting
- relationship card line formatting
- relationship debug output formatting
- dashboard embed generation
- admin dashboard embed generation
- relationship announcements / update message builders

**Suggested destinations:**
- `relationship_presenters.py`
- `relationship_embeds.py`
- `relationship_announcements.py`
- `relationship_formatters.py`

**Expected outcome:**
- cogs become easier to read
- formatting logic becomes reusable
- UI output changes can be made without touching command/controller logic

---

### 6. Move Discord UI classes into separate `views` modules
**Status:** [x] Complete

- [x] Extract relationship UI classes from `relationship_cog.py` → `bot/views/relationship_views.py`
- [x] Extract admin UI classes from `admin_cog.py` → `bot/views/admin_views.py`
- [x] Create `bot/views` module with proper package structure
- [x] Update cog imports to reference extracted view modules
- [x] Preserve all existing behavior and method signatures

#### Notes
- Views currently retain references to their respective cogs (`RelationshipCog`, `AdminCog`)
- Protected member access (`_methods`) is still present and accepted as a transitional state
- No behavioral refactoring performed during this step (structure-only)

#### Result
- Significant reduction in cog file size
- Clear separation between:
  - Command/control layer (Cogs)
  - UI interaction layer (Views)
- Foundation established for full UI decoupling in future steps

---

### 7. Replace protected view calls with public handler methods
**Status:** [~] In progress

- [x] Step 7A – Public method boundary (complete)
  - [x] Add public view-handler methods to `RelationshipCog`
  - [x] Add public view-handler methods to `AdminCog`
  - [x] Update `relationship_views.py` to call public handler methods instead of protected `_methods`
  - [x] Update `admin_views.py` to call public handler methods instead of protected `_methods`
  - [x] Preserve all existing behavior, arguments, and interaction flows
  - [x] Keep views structurally separated in `bot/views`

- [~] Step 7B – View → handler decoupling

#### Notes
- Views may still retain references to their respective cogs during this step
- This step removes protected member access from the UI layer without fully replacing cog dependencies yet
- No service/presenter injection required during this step
- This is an interface cleanup step, not a behavioral rewrite

#### Result
- Extracted views no longer call protected cog internals directly
- Cog/view boundary becomes explicit through public handler methods
- UI layer becomes safer, cleaner, and easier to decouple further
- Foundation established for replacing cog references with handler/service/presenter injection in future steps

---

## Phase 3

### 8. Split relationship moderation commands into `admin_relationship_cog.py`
**Status:** [ ] Planned

**Purpose:**
Remove relationship-specific moderator/admin commands from the broader `admin_cog.py` and give them their own bounded home.

**Would likely include:**
- request update/edit commands
- request view/debug commands
- user relationship history/admin inspection
- reset/force-create relationship admin commands
- type-list and related moderation-only relationship controls

**Expected outcome:**
- `admin_cog.py` shrinks and becomes more focused
- relationship moderation becomes its own subsystem

---

### 9. Split `relationship_cog.py` by responsibility
**Status:** [ ] Planned

**Purpose:**
Break the giant relationship cog into focused modules.

**Possible split:**
- `relationship_public_cog.py`
- `relationship_dashboard_service.py`
- `relationship_views.py`
- `relationship_presenters.py`
- `relationship_announcements.py`

**Expected outcome:**
- public interaction handling, dashboards, presentation, and announcement logic stop living in one mega file
- relationship subsystem becomes easier to reason about

---

### 10. Split `relationship_service.py` by concern
**Status:** [ ] Planned

**Purpose:**
Break the oversized domain service into focused services/repositories.

**Possible split:**
- `relationship_repository.py`
- `relationship_query_service.py`
- `relationship_workflow_service.py`
- `relationship_admin_service.py`
- `relationship_migration_service.py`
- `family_tree_service.py`

**Expected outcome:**
- fewer god-objects
- better test boundaries
- easier future maintenance and lower coupling

---

## Anticipated steps after Phase 3

### 11. Introduce structured result objects/dataclasses
**Status:** [>] Anticipated

**Purpose:**
Replace temporary dictionary-based service responses with typed dataclasses or result objects.

**Examples:**
- `AdminRelationshipUpdateResult`
- `RequestResolutionResult`
- `RelationshipActionResult`

**Expected outcome:**
- safer interfaces
- less fragile string-key access
- improved readability and testability

---

### 12. Centralize announcement handling
**Status:** [>] Anticipated

**Purpose:**
Move relationship announcement side effects out of cogs into a dedicated announcement service.

**Potential destination:**
- `relationship_announcement_service.py`

**Expected outcome:**
- domain-triggered messaging is handled consistently
- command handlers no longer manage business side effects directly

---

### 13. Normalize shared permission/policy checks
**Status:** [>] Anticipated

**Purpose:**
Centralize admin/moderator permission logic and feature flag checks.

**Potential destination:**
- `relationship_access_policy.py`
- or shared `permissions.py`

**Expected outcome:**
- fewer repeated authorization checks
- clearer access boundaries
- easier auditing of staff-only behavior

---

### 14. Refactor `main.py` into a thin composition root
**Status:** [>] Anticipated

**Purpose:**
Reduce `main.py` to configuration, build, bootstrap, and run orchestration.

**Likely split:**
- config loading
- logging setup
- bot factory/build step
- bootstrap/setup step
- runner/shutdown step

**Expected outcome:**
- entrypoint becomes boring and maintainable
- app startup behavior is cleaner and easier to test

---

### 15. Move blocking DB/file work off the event loop
**Status:** [>] Anticipated

**Purpose:**
Reduce latency and responsiveness issues caused by synchronous SQLite and file I/O inside async command/event flows.

**Potential options:**
- `aiosqlite`
- `asyncio.to_thread(...)`
- isolated repository access layer

**Expected outcome:**
- better responsiveness under load
- cleaner async behavior
- more stable command handling

---

### 16. Expand targeted tests around new seams
**Status:** [>] Anticipated

**Purpose:**
Take advantage of newly extracted services and presenters by testing them directly.

**Priority areas:**
- admin relationship update workflows
- request resolution edge cases
- query service lookups/autocomplete backing logic
- presenter/formatter output
- announcement conditions
- permission gates

**Expected outcome:**
- refactors become safer
- regressions are caught closer to the source
- confidence increases as architecture improves

---

## Working Rules During Refactor
- keep cogs thin
- do not let services depend on cogs
- do not put Discord interaction response formatting inside services
- prefer extracting shared logic downward into services/query layers
- avoid turning new services into junk drawers
- use temporary dict results only as a transitional step; replace with typed result objects later

---

## Current Recommended Execution Order
1. [x] Create `relationship_query_service.py`
2. [x] Create `relationship_admin_service.py`
3. [x] Replace `AdminCog -> RelationshipCog` calls with service calls
4. [x] Introduce relationship read models / DTOs between query layer and cog
5. [x] Move formatting/embed generation into presenters
6. [x] Move Discord UI classes into separate `views` modules
7. [~] Replace protected view calls with public handler methods
8. [ ] Split relationship moderation into `admin_relationship_cog.py`
9. [ ] Split `relationship_cog.py` by responsibility
10. [ ] Split `relationship_service.py` by concern
11. [>] Introduce structured result objects/dataclasses
12. [>] Centralize announcement handling
13. [>] Normalize permission/policy checks
14. [>] Refactor `main.py`
15. [>] Move blocking I/O off the event loop
16. [>] Expand targeted tests
