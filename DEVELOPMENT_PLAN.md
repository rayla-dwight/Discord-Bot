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

1. Harden relationship report-action workflow with explicit moderation queue integration.
2. Add richer operator telemetry dashboards for command outcomes and error reason codes.
3. Expand role and channel policy controls for relationship actions.
4. Continue improving migration tooling for any additional legacy datasets.
5. Increase test coverage to meet the 80% gate and eliminate DB resource warnings by adding targeted tests and fixing connection handling.
