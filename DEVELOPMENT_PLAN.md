# Production Development Plan: Modular Discord Bot (Python)

> Framework target: **latest `discord.py` app-command architecture**.

## Current snapshot (as of 2026-04-04)

- **Core commands live:** `/ping`, `/restart`, `/admin_setup`, `/relationship`, `/admin_relationship`.
- **Architecture state:** Cog/service/util separation is established and covered by tests.
- **Operational state:** Supervisor-compatible restart flow and runtime override controls are in place.
- **Command registration policy:** Slash commands are intended to be registered directly to the configured guild via `COMMAND_GUILD_ID`, not synced globally.
- **Domain state:** Relationship workflows include request lifecycle, admin controls, and channel-based interaction support.
- **Quality state:** Full test suite is currently **not green** (constructor/signature drift in `tests/bot/test_main.py` and assertion drift in select cog tests).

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
5. **[TODO]** Expanded moderation/report escalation workflow integration.
6. **[IN_PROGRESS]** Testing stabilization: relationship/importer tests exist, but a request-channel test currently fails due to service-test-double mismatch and should be updated with current service shape.

### D) Reliability and operations

1. **[DONE]** Restart in-progress guard and dedicated restart exit code (`85`).
2. **[DONE]** Status message lifecycle behavior.
3. **[DONE]** Production operations runbook.
4. **[DONE]** Security notes and threat model.
5. **[DONE]** Guild-scoped slash command registration contract (`COMMAND_GUILD_ID`) with no intentional global sync path.
6. **[TODO]** Additional chaos-style restart and Discord API failure simulations.
7. **[IN_PROGRESS]** Test harness drift cleanup: align `AdoptionBot` tests with current constructor contract (`settings` requirement) and restart-cog response assertions.

---

## 3) Next priorities (ordered)

1. **[IN_PROGRESS]** Restore green test suite and coverage margin: resolve remaining failures and drift in the targeted bot/cog test modules.
2. **[TODO]** Add regression coverage proving every slash-command cog continues to register only to `COMMAND_GUILD_ID` and never sync globally.
3. **[TODO]** Expanded moderation/report escalation workflow: connect request-channel `report` interactions to a staff-review path (channel/webhook/log pipeline) with traceable audit metadata.
4. **[TODO]** Family tree visualization system: implement `/family_tree` in `bot/cogs/relationship_cog.py` with traversal logic in `bot/services/relationship_service.py`.
5. **[TODO]** Chaos-style resilience simulations: add restart/Discord API fault-injection coverage to validate graceful degradation behavior.
