# Production Development Plan: Modular Discord Bot (Python)

> Framework target: **latest `discord.py` app-command architecture**.

## Current snapshot (as of 2026-04-05)

- **Core commands live:** `/ping`, `/relationship`, `/relationship_dashboard`, `/admin ...`.
- **Architecture state:** Cog/service/util separation is established and covered by tests.
- **Operational state:** Supervisor-compatible restart flow and runtime override controls are in place.
- **Command registration policy:** Slash commands are intended to be registered directly to the configured guild via `COMMAND_GUILD_ID`, not synced globally.
- **Domain state:** Relationship workflows include request lifecycle, admin controls, and channel-based interaction support, with admin relationship-type editing intentionally moving to developer-only ownership.
- **Quality state:** Full test suite is green, with recent regression coverage added for guild-scoped sync, admin confirmations/cooldowns, report escalation, dashboard rehydration, periodic cleanup scheduling, and managed ephemeral response cleanup.

---

## 1) Architecture overview

### Bot bootstrap (`bot/main.py`)

- Loads config and logging.
- Loads cogs and syncs commands only to the configured guild (`COMMAND_GUILD_ID`).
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

Admin slash command overhaul planning is tracked separately in [ADMIN_SLASH_COMMANDS_OVERHAUL_TODO.md](/c:/Users/Meowlyn/adoption_bot/ADMIN_SLASH_COMMANDS_OVERHAUL_TODO.md) and is intentionally not duplicated in this file.

### A) Platform foundation

1. **[DONE]** Package structure and module boundaries.
2. **[DONE]** Typed configuration loader.
3. **[DONE]** Structured logging bootstrap.
4. **[DONE]** Test harness + coverage gate.

### B) Command and control plane

1. **[DONE]** `/ping` command boundary.
2. **[DONE]** Shared app-command error boundary.
3. **[DONE]** Restart governance and audit semantics.

### C) Relationship domain

1. **[DONE]** Relationship persistence schema and type definitions.
2. **[DONE]** User lifecycle actions (create/accept/reject/cancel/end/view).
3. **[DONE]** Admin relationship tooling.
4. **[DONE]** Request channel projection and interaction handling.
5. **[DONE]** Expanded moderation/report escalation workflow integration.
6. **[IN_PROGRESS]** Reliability hardening for startup/restart edge cases (startup smoke coverage and broader failure simulations remain).
7. **[DONE]** Relationship UX cleanup for pending visibility, single-row relationship view output, relationship IDs, and end/cancel member selection flows.
8. **[DONE]** Managed ephemeral response cleanup across primary user/admin interaction surfaces.
9. **[DONE]** Testing stabilization for constructor drift, restart/admin assertions, and request-channel test-double alignment.

### D) Reliability and operations

1. **[DONE]** Restart in-progress guard and dedicated restart exit code (`85`).
2. **[DONE]** Status message lifecycle behavior.
3. **[DONE]** Production operations runbook.
4. **[DONE]** Security notes and threat model.
5. **[DONE]** Guild-scoped slash command registration contract (`COMMAND_GUILD_ID`) with no intentional global sync path.
6. **[TODO]** Additional chaos-style restart and Discord API failure simulations.
7. **[DONE]** Test harness drift cleanup: `AdoptionBot` constructor expectations, restart/admin assertions, and guild-scope regression coverage are aligned.

---

## 3) Next priorities (ordered)

1. **[DONE]** Restore green test suite and coverage margin.
2. **[DONE]** Add regression coverage proving slash-command setup remains guild-scoped to `COMMAND_GUILD_ID`.
3. **[DONE]** Expanded moderation/report escalation workflow for request-channel `report` interactions with audit metadata.
4. **[TODO]** Family tree visualization system: implement `/family_tree` in `bot/cogs/relationship_cog.py` with traversal logic in `bot/services/relationship_service.py`.
5. **[TODO]** Chaos-style resilience simulations: add restart/Discord API fault-injection coverage to validate graceful degradation behavior.
6. **[DONE]** Admin-surface hardening: relationship-type and announcement-template mutation flows remain developer-only.

## Future task list

1. **[TODO]** Family tree visualization system with partner/type/status annotations and pagination for large trees.
2. **[TODO]** Startup smoke coverage in staging that validates `/admin restart` plus the first user interaction after boot.
3. **[TODO]** Chaos-style restart and Discord API fault simulations for status posting, dashboard rehydration, and request-channel interactions.
4. **[TODO]** Final admin ownership cleanup: move or retire legacy admin-only helpers still living in `relationship_cog.py`.
5. **[TODO]** Operator documentation pass: permissions matrix, migration notes, rollback guidance, and release notes for the `/admin ...` surface.
6. **[TODO]** Audit trail policy: define moderator log destination, retention, and which destructive actions must emit staff-visible records.

---

## Relationship reliability todo (from current notes)

1. **[DONE]** Fix duplicate detection so expired temporary/trial rows do not block new requests for the same pair/type.
2. **[DONE]** Add regression test for trial duplicate false-positive when prior rows are expired.
3. **[DONE]** Improve `on_ready` status reporting by falling back to `fetch_channel(...)` when the status channel is not yet cached.
4. **[TODO]** Add startup smoke test that performs a relationship command immediately after restart in staging.
5. **[DONE]** Add instrumentation for first-interaction failures post-restart (reason code + correlation id + command name).
6. **[DONE]** Add periodic cleanup scheduling for expired temporary relationships (not only manual cleanup paths).
7. **[DONE]** Add idempotent dashboard/request-view rehydration checks during startup to reduce first-use cold path surprises.

## Relationship flawless testing checklist

- **Service-layer correctness**
  - Create/accept/reject/cancel/end transitions (including invalid actors and stale request IDs).
  - Duplicate checks for pending, accepted, and expired temporary/trial rows.
  - Exclusive type constraints and self-relationship constraints.
  - Metadata and request-id integrity for both directional rows.
- **Cog/interaction behavior**
  - Slash command happy paths and permission-denied paths.
  - Button interactions (`accept`, `reject`, `report`) with wrong-user protection.
  - First interaction after cold start and after restart.
  - Dashboard/view pagination behavior with empty and large datasets.
- **Operations/restart**
  - `/admin restart` authorization + ack update contract.
  - Restart lifecycle status: shutdown-start, pending ack resolution, online post-ready.
  - Prestart `git pull` execution and logging in virtualenv context.
  - Failure-path validation when status channel cache is cold/unavailable.
