# Immediate TODO List

Last updated: 2026-04-05

This checklist condenses the current priorities from `DEVELOPMENT_PLAN.md` and `ADMIN_SLASH_COMMANDS_OVERHAUL_TODO.md` into one execution-focused queue.

## P0 - Restore a stable baseline

- [x] Fix failing tests in `tests/bot/test_main.py` caused by `AdoptionBot` constructor/signature drift.
- [x] Fix assertion drift in affected cog tests, especially restart/admin response expectations.
- [x] Fix the failing request-channel test caused by service-test-double mismatch.
- [x] Run the full test suite and confirm coverage margin is back to green.

## P1 - Lock down command registration and startup reliability

- [x] Add regression tests proving slash commands sync only to `COMMAND_GUILD_ID`.
- [x] Add regression tests proving legacy admin commands are not registered anymore.
- [ ] Add startup smoke coverage for first interaction after restart.
- [x] Add instrumentation for post-restart first-interaction failures:
  - reason code
  - audit/correlation ID
  - command name
- [ ] Add cold-cache/status-channel failure simulations.

## P2 - Finish admin response consistency

- [ ] Audit remaining admin helper responses in `bot/cogs/relationship_cog.py`.
- [ ] Ensure every admin response uses the shared admin embed/audit helper.
- [ ] Ensure every admin response includes:
  - action key
  - reason code
  - audit ID
- [ ] Add next-step hints to admin error states.
- [ ] Add better empty-state UX for admin view commands.

## P3 - Destructive action safety

- [ ] Add a shared preflight preview component for destructive admin actions.
- [x] Add mandatory confirmation for `/admin restart`.
- [x] Add mandatory confirmation for `/admin relationship user-clear-history`.
- [ ] Define which destructive admin actions also post staff-visible audit logs.
- [x] Add cooldowns/throttling for:
  - `/admin restart`
  - `/admin config set`

## P4 - Guided admin workflows

- [ ] Implement reusable guided admin components:
  - user picker
  - relationship type select
  - request ID picker
  - confirm/cancel view
- [ ] Expand guided flows for `/admin relationship ...` actions that still depend on raw slash parameters.
- [ ] Decide whether to finish or remove the older `_build_admin_quick_action_view` path.
- [ ] Add preflight validation screens showing parsed inputs and expected side effects.
- [x] Add moderator-facing in-app help for the `/admin ...` tree.

## P5 - Config UX cleanup

- [x] Refactor `/admin config ...` from env-var wording to moderator-facing categories.
- [x] Add current value, pending value, and impact summary before save.
- [x] Add validate-only mode.
- [ ] Add rollback helpers for single setting and category resets.
- [x] Keep sensitive values redacted.

## P6 - Relationship reliability and moderation workflows

- [x] Add periodic cleanup scheduling for expired temporary relationships.
- [x] Add idempotent request/dashboard rehydration checks on startup.
- [x] Implement the moderation/report escalation workflow for request-channel `report` actions.
- [x] Fix member-selection flows for `cancel_request` and `end` when users do not preselect a target.
- [x] Ensure `/relationship action:view` shows pending relationships, relationship IDs, and no duplicate forward/reverse rows.
- [x] Add managed ephemeral response cleanup across primary interaction flows so new ephemeral responses replace older ones for the same user.
- [ ] Define the operational audit trail destination and retention for moderator actions.
- [ ] Add chaos-style restart and Discord API failure simulations.

## P7 - Cleanup and documentation

- [ ] Define final ownership boundaries across:
  - `bot/cogs/admin_cog.py`
  - `bot/cogs/admin_setup_cog.py`
  - `bot/cogs/relationship_cog.py`
  - shared utilities/services
- [ ] Remove leftover legacy admin-only logic from `bot/cogs/relationship_cog.py`.
- [ ] Remove or repurpose `bot/cogs/admin_setup_cog.py` after config UX replacement is complete.
- [ ] Update `README.md` with the `/admin ...` command tree.
- [ ] Add moderator migration notes, permissions matrix, release notes, and rollback guidance.

## Suggested working order

1. Finish remaining admin response consistency work.
2. Add startup smoke coverage and failure-path simulations.
3. Define audit trail destination/retention for moderator actions.
4. Expand guided `/admin relationship ...` workflows.
5. Add rollback helpers for config UX.
6. Finish cleanup and docs.
