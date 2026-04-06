# Production Development Plan: Modular Discord Bot (Python)

> Framework target: **latest `discord.py` app-command architecture**.

## Current snapshot (as of 2026-04-05)

- **Core commands live:** `/ping`, `/relationship`, `/relationship_dashboard`, `/admin ...`, `/moderator ...`.
- **Architecture state:** Cog/service/util separation is established and covered by tests.
- **Operational state:** Supervisor-compatible restart flow and runtime override controls are in place.
- **Command registration policy:** Slash commands are intended to be registered directly to the configured guild via `COMMAND_GUILD_ID`, not synced globally.
- **Domain state:** Relationship workflows include request lifecycle, separate `/admin ...` and `/moderator ...` command surfaces, channel-based interaction support, and guided flows for staff review plus operator runtime controls.
- **Quality state:** Full test suite is green, with recent regression coverage added for guild-scoped sync, admin confirmations/cooldowns, report escalation, dashboard rehydration, periodic cleanup scheduling, managed ephemeral response cleanup, and relationship-service schema/backfill compatibility.
- **Testing posture:** Aim for effectively complete automated coverage on high-risk bot logic when reasonable, with judgment for low-value UI boilerplate and connector/test-double noise.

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

### A) Platform foundation

1. **[DONE]** Package structure and module boundaries.
2. **[DONE]** Typed configuration loader.
3. **[DONE]** Structured logging bootstrap.
4. **[DONE]** Test harness + coverage gate.

### B) Command and control plane

1. **[DONE]** `/ping` command boundary.
2. **[DONE]** Shared app-command error boundary.
3. **[DONE]** Restart governance and audit semantics.
4. **[DONE]** Separate `/admin ...` and `/moderator ...` command architecture with guild-scoped registration and retirement of legacy aliases.
5. **[DONE]** Operator-facing config UX under `/admin config ...` with categories, validate-only mode, and impact summaries.
6. **[DONE]** Admin safety controls including confirmations, cooldowns, and shared embed/audit response patterns.

### C) Relationship domain

1. **[DONE]** Relationship persistence schema and type definitions.
2. **[DONE]** User lifecycle actions (create/accept/reject/cancel/end/view).
3. **[DONE]** Admin relationship tooling.
4. **[DONE]** Request channel projection and interaction handling.
5. **[DONE]** Expanded moderation/report escalation workflow integration.
6. **[IN_PROGRESS]** Reliability hardening for startup/restart edge cases.
   Unit coverage now includes restart-ready smoke flow, status-channel cold-cache handling, pending-restart watchdog behavior, dashboard rehydration fallbacks, and request-channel delivery failure tolerance. Remaining work is broader chaos-style simulation depth and staging/manual restart validation.
7. **[DONE]** Relationship UX cleanup for pending visibility, single-row relationship view output, relationship IDs, and end/cancel member selection flows.
8. **[DONE]** Managed ephemeral response cleanup across primary user/admin interaction surfaces.
9. **[DONE]** Testing stabilization for constructor drift, restart/admin assertions, and request-channel test-double alignment.
10. **[IN_PROGRESS]** Relationship model overhaul: separate lifecycle semantics, reduce metadata overloading, and move toward relationship-centric service abstractions.

### D) Reliability and operations

1. **[DONE]** Restart in-progress guard and dedicated restart exit code (`85`).
2. **[DONE]** Status message lifecycle behavior.
3. **[DONE]** Production operations runbook.
4. **[DONE]** Security notes and threat model.
5. **[DONE]** Guild-scoped slash command registration contract (`COMMAND_GUILD_ID`) with no intentional global sync path.
6. **[IN_PROGRESS]** Additional chaos-style restart and Discord API failure simulations.
   Partial coverage exists for restart watchdog failures, presence/status reporting faults, dashboard rehydration failures, and request-channel/report delivery errors. Remaining work is broader fault-injection depth and environment-level validation.
7. **[DONE]** Test harness drift cleanup: `AdoptionBot` constructor expectations, restart/admin assertions, and guild-scope regression coverage are aligned.

---

## 3) Next priorities (ordered)

1. **[DONE]** Restore green test suite and coverage margin.
2. **[DONE]** Add regression coverage proving slash-command setup remains guild-scoped to `COMMAND_GUILD_ID`.
3. **[DONE]** Expanded moderation/report escalation workflow for request-channel `report` interactions with audit metadata.
4. **[IN_PROGRESS]** Family tree visualization system: `/family_tree` now uses Graphviz-generated image output as the primary runtime contract, with startup/runtime checks treating Graphviz as required infrastructure. Remaining work is host-level validation and any final presentation polish after live usage.
5. **[IN_PROGRESS]** Chaos-style resilience simulations: expand restart/Discord API fault-injection coverage to validate graceful degradation behavior.
6. **[DONE]** Admin-surface hardening: relationship-type and announcement-template mutation flows remain developer-only.
7. **[IN_PROGRESS]** Relationship model overhaul: clarify status semantics, promote key metadata to first-class columns, and improve lifecycle/audit fidelity.
8. **[DONE]** Relationship view UX: default to active relationships, with a selector-driven view switcher for pending/history and future expansion.

## 4) Open work and execution plan

This is the single source of truth for active and incomplete work. The old standalone `NEXT_STEPS_TODO.md` checklist has been retired.

### P0) Real-host validation

1. **[TODO]** Run staging/manual validation for `/admin restart`.
2. **[TODO]** Verify the bot returns online cleanly after restart on the real host.
3. **[TODO]** Verify the first relationship interaction after restart works immediately in staging.
4. **[TODO]** Verify Graphviz is installed on the deployed host and `dot -V` succeeds.
5. **[TODO]** Run `/family_tree` on the deployed bot and confirm it sends a PNG successfully.

### P1) Resilience and fault injection

1. **[IN_PROGRESS]** Expand chaos-style restart and Discord API fault-injection coverage.
   Partial coverage now exists for restart watchdog failures, status/presence faults, dashboard rehydration failures, request-channel/report delivery failures, and startup edge cases. Remaining work is broader simulation depth plus staging/manual validation.
2. **[TODO]** Add any remaining high-risk restart/status/dashboard/request-channel failure-path coverage.
3. **[TODO]** Re-run focused restart and relationship reliability suites with a workspace-local `--basetemp` when Windows temp-path permissions are unreliable.

### P2) Moderator/admin boundary cleanup

1. **[IN_PROGRESS]** Finish the remaining ownership cleanup between `bot/cogs/admin_cog.py`, `bot/cogs/admin_setup_cog.py`, and `bot/cogs/relationship_cog.py`.
2. **[TODO]** Decide whether `bot/cogs/admin_setup_cog.py` should be retired or repurposed as a thin compatibility layer.
3. **[TODO]** Finish guided/preflight polish for workflows that still depend on raw slash parameters.
4. **[TODO]** Remove or narrow leftover legacy admin-only helper code in `relationship_cog.py` that is no longer truly shared.

### P3) Relationship model overhaul

1. **[IN_PROGRESS]** Promote the remaining core identity fields out of `metadata` into first-class columns where appropriate.
2. **[IN_PROGRESS]** Expand relationship-centric service read models so cogs no longer need to collapse or dedupe row pairs manually.
3. **[IN_PROGRESS]** Finish migrating relationship-type behavior off legacy `attributes` and onto the typed config shape.
4. **[IN_PROGRESS]** Continue reworking admin mutation paths so structural edits consistently re-run invariants instead of bypassing lifecycle validation.

### P4) Coverage push

1. **[TODO]** Push toward near-complete automated coverage where it is reasonable for restart lifecycle behavior.
2. **[TODO]** Push toward near-complete automated coverage where it is reasonable for moderator/admin mutation flows.
3. **[TODO]** Push toward near-complete automated coverage where it is reasonable for relationship history and lifecycle edge cases.
4. **[TODO]** Push toward near-complete automated coverage where it is reasonable for family-tree traversal and rendering behavior.

### P5) Final roadmap cleanup

1. **[TODO]** Re-audit this development plan against the codebase after the items above are done.
2. **[TODO]** Remove stale TODO items so only true environment-level or unresolved work remains open.

### Suggested execution order

1. **[TODO]** Finish the remaining code-only work first: admin boundary cleanup, guided workflow polish, and relationship-model internals.
2. **[TODO]** Expand the remaining resilience and fault-injection coverage.
3. **[TODO]** Do the final targeted coverage push.
4. **[TODO]** Finish environment validation on the real bot host.
5. **[TODO]** Re-audit the roadmap and close what is truly done.

---

## Admin slash command overhaul status

This workstream is now considered merged into the main development plan rather than tracked separately.

### Completed

1. **[DONE]** Operator-only `/admin ...` and moderator-facing `/moderator ...` trees replaced fragmented legacy command names at runtime.
2. **[DONE]** Shared admin embed/audit response contract is in place for the primary admin surface.
3. **[DONE]** `/admin restart` and `/moderator relationship user-clear-history` use explicit confirmation.
4. **[DONE]** `/admin restart` and `/admin config set` have cooldown/throttling protections.
5. **[DONE]** `/moderator relationship guide`, `/moderator help`, and `/admin help` provide distinct moderator/operator guidance.
6. **[DONE]** `/admin config ...` is task-oriented instead of purely env-var-oriented.
7. **[DONE]** Relationship type mutation and announcement-template mutation remain developer-only.

### Remaining cleanup reference

Open admin-surface cleanup is tracked in `Section 4: Open work and execution plan`.

1. **[DONE]** Add permissions matrix, migration notes, rollback guidance, and release notes for operators.

---

## Relationship model overhaul backlog

1. **[DONE]** Split request-state semantics from relationship-state semantics so `rejected`, `cancelled`, `ended`, and `expired` are distinct lifecycle outcomes.
2. **[IN_PROGRESS]** Promote `request_id`, `initiator_id`, and other core identity fields out of `metadata` into first-class columns.
   Compatibility pass complete: `request_id` and `initiator_id` now exist as first-class columns in `relationships`, with startup backfill for older databases and regression coverage for migration safety.
3. **[DONE]** Add explicit lifecycle timestamps and actor fields such as `ended_at`, `cancelled_at`, `rejected_at`, `confirmed_by_user_id`, and `ended_by_user_id`.
4. **[DONE]** Keep paired forward/reverse rows as the chosen storage model for this roadmap, while continuing to prefer relationship-centric aggregate read models at the service boundary.
5. **[IN_PROGRESS]** Introduce relationship-centric service read models so cogs do not need to manually collapse/dedupe row pairs.
   Initial aggregate pass complete: the service now exposes relationship records for user/request lookups, and the main relationship view/request-id picker paths prefer those aggregates with compatibility fallbacks for lightweight test doubles.
6. **[IN_PROGRESS]** Replace `attributes: dict[str, bool]` with a typed relationship-type configuration shape that can express expiration, visibility, and announcement behavior.
   Initial service-layer pass complete: relationship types now carry a typed config object with compatibility shims for legacy `attributes` consumers, plus support for typed expiration/visibility/announcement settings. The admin relationship-type list/debug surfaces and guided add-type preset workflow now also use the typed config shape internally. New relationship rows now persist a `type_config` metadata snapshot and use typed config for view visibility and announcement behavior, with legacy `attributes` retained only as a compatibility mirror.
7. **[IN_PROGRESS]** Rework admin mutation paths so structural edits re-run invariants instead of directly bypassing lifecycle validation.
   Service-layer invariant checks now block invalid admin edits that would create self-relationship violations, duplicate active/pending pairs, exclusive accepted-state conflicts, and invalid lifecycle/timestamp combinations such as ending a pending request or placing lifecycle timestamps before `created_at`.
8. **[DONE]** Expiration cleanup now follows an explicit expire-in-place policy.
   Temporary relationships transition to `expired` while preserving history instead of being hard-deleted during normal cleanup.
9. **[DONE]** Add migration and regression coverage that pins current behavior before a schema redesign begins.

---

## Relationship reliability reference notes

1. **[DONE]** Fix duplicate detection so expired temporary/trial rows do not block new requests for the same pair/type.
2. **[DONE]** Add regression test for trial duplicate false-positive when prior rows are expired.
3. **[DONE]** Improve `on_ready` status reporting by falling back to `fetch_channel(...)` when the status channel is not yet cached.
4. Environment-level restart smoke validation is tracked in `Section 4: Open work and execution plan`.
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
