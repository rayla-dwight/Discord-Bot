# Production Development Plan: Modular Discord Bot (Python)

> Framework target: **latest `discord.py` app-command architecture**.

## Current snapshot (as of 2026-04-01)

- **Core commands live:** `/ping`, `/restart`, `/admin_setup`, `/relationship`, `/admin_relationship`.
- **Architecture state:** Cog/service/util separation is established and covered by tests.
- **Operational state:** Supervisor-compatible restart flow and runtime override controls are in place.
- **Domain state:** Relationship workflows include request lifecycle, admin controls, and channel-based interaction support.

---

## 1) Architecture overview

### Bot bootstrap (`bot/main.py`)

- Loads config and logging.
- Loads cogs and syncs commands (guild or global).
- Handles lifecycle events and restart-aware process exit behavior.

### Cogs layer (`bot/cogs/`)

- Discord interaction boundaries only.
- Keeps user interaction logic separated from persistence/business rules.

### Services layer (`bot/services/`)

- `status_service.py`: status message projection and update behavior.
- `restart_service.py`: authorization and controlled restart execution.
- `relationship_service.py`: relationship graph lifecycle and request orchestration.

### Utilities (`bot/utils/`)

- Config loading + validation.
- Permission helpers.
- Shutdown helpers.
- Logging setup.

---

## 2) Backlog status

Statuses: `TODO`, `IN_PROGRESS`, `DONE`.

### A) Platform foundation

1. **[DONE]** Package structure and module boundaries.
2. **[DONE]** Typed configuration loader.
3. **[DONE]** Structured logging bootstrap.
4. **[DONE]** Test harness + coverage gate.

### B) Command and control plane

1. **[DONE]** `/ping` command boundary.
2. **[DONE]** Shared app-command error boundary.
3. **[DONE]** Restart governance and audit semantics.
4. **[DONE]** Runtime override management command (`/admin_setup`).

### C) Relationship domain

1. **[DONE]** Relationship persistence schema and type definitions.
2. **[DONE]** User lifecycle actions (create/accept/reject/cancel/end/view).
3. **[DONE]** Admin relationship tooling.
4. **[DONE]** Request channel projection and interaction handling.
5. **[TODO]** Expanded moderation/report escalation workflow integration.
6. **[IN_PROGRESS]** Testing: add unit and integration tests targeting `relationship_cog` flows and the legacy importer (`bot/tools/import_legacy_relationships.py`) to improve coverage.

### D) Reliability and operations

1. **[DONE]** Restart in-progress guard and dedicated restart exit code (`85`).
2. **[DONE]** Status message lifecycle behavior.
3. **[DONE]** Production operations runbook.
4. **[DONE]** Security notes and threat model.
5. **[TODO]** Additional chaos-style restart and Discord API failure simulations.
6. **[IN_PROGRESS]** Fix SQLite connection/resource leaks in services and tests; add tests exercising lifecycle code to reduce ResourceWarnings and improve reliability.

---

## 3) Next priorities

1. **[DONE]** Enhance relationship view display: Update `bot/cogs/relationship_cog.py` to fetch and display user display names instead of raw user IDs in relationship listings. Cache display names in the database for offline access. Evaluate and implement UI improvements to the view embed, such as better formatting or pagination.
2. **[DONE]** Add relationship type management tests: Create unit tests in `tests/bot/cogs/test_relationship_cog_interactions.py` for the relationship type creation flow, including validation and error cases.
3. **[DONE]** Add temporary relationship tests: Add tests in `tests/bot/services/test_relationship_service.py` for creating relationships with the `temporary` flag, covering creation, acceptance, and expiration scenarios.
4. **[DONE]** Implement temporary relationship backend: Modify `bot/services/relationship_service.py` to support temporary relationships with automatic cleanup after a configurable duration. Add database schema changes if needed and update relationship lifecycle methods.
5. **[DONE]** Bot-wide UI enhancements: Review and improve Discord embeds and messages across all cogs (`bot/cogs/`) for consistency, readability, and user engagement. Focus on color schemes, icons, and layout.
6. **[DONE]** Simplify slash command interfaces: Refactor `/relationship` command in `bot/cogs/relationship_cog.py` to use fewer arguments by introducing ephemeral interaction modals or buttons for user selections, maintaining full functionality.
7. **[DONE]** Enhance adoption announcements: Update announcement logic in `bot/services/relationship_service.py` and related cogs to make adoption feeds more engaging with emojis, celebratory language, and optional custom messages.
8. **[DONE]** End-to-end adoption flow testing**: Add comprehensive integration tests in `tests/bot/cogs/test_relationship_cog.py` covering the full adoption lifecycle: request creation, acceptance/rejection/cancellation, and relationship termination.
9. **[DONE]** Role-based access control for relationships**: Implement role restrictions in `bot/services/relationship_service.py` and `bot/utils/permissions.py`, with admin-configurable settings via `/admin_setup` for required roles to initiate specific relationship actions.
10. **Family tree visualization system**: Develop a new `/family_tree` command in `bot/cogs/relationship_cog.py` that generates a graphical family tree embed showing relationship connections, using graph traversal in `bot/services/relationship_service.py`.
