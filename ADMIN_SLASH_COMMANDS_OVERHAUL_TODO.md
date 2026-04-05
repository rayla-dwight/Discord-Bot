# Admin Slash Commands Overhaul TODO

## Current runtime admin surface

Active admin-facing slash commands now register under `/admin ...`:

- `/admin restart`
- `/admin config view`
- `/admin config set`
- `/admin relationship create`
- `/admin relationship approve`
- `/admin relationship request-view`
- `/admin relationship request-update`
- `/admin relationship user-view`
- `/admin relationship user-clear-history`
- `/admin relationship-type list`

Legacy admin command names have been retired from runtime registration.

---

## Scope audited

Current implementation spans:

- `bot/cogs/admin_cog.py`
- `bot/cogs/admin_setup_cog.py`
- `bot/cogs/relationship_cog.py`
- `bot/cogs/restart_cog.py`
- `bot/utils/admin_ui.py`

---

## Current state summary

### What is already done

- Shared admin response helper exists for consistent embeds and audit IDs.
- The bot now uses a unified `/admin ...` command tree as the active admin surface.
- Legacy admin command names are no longer registered at runtime.
- Entry-point permission-denied and top-level validation responses are more consistent than before.
- Downstream relationship-admin result and confirmation responses are largely normalized to the shared embed/audit format.
- `/admin relationship guide` now includes guided user, relationship-type, and request-ID-specific flows for common moderator actions.
- `/admin help` now provides an in-app command map for moderators.
- `/admin restart` and `/admin relationship user-clear-history` now require explicit confirmation.
- Cooldowns now exist for `/admin restart` and `/admin config set`.
- `/admin config ...` now includes category-oriented views plus validate-only and impact-summary support.
- Operator-facing docs now describe the active `/admin ...` runtime surface instead of the retired legacy command names.

### What is still incomplete

- Some downstream admin success/error responses may still come from older helper methods and should be audited to ensure they all use the shared contract.
- Guided flows are improving, but some admin work still relies on raw slash parameters instead of fully guided previews.
- Destructive actions are not consistently using preflight previews plus explicit confirmation.
- Config UX is still env-var-first instead of moderator-task-first.
- Legacy admin implementation code still exists behind the new runtime surface and needs explicit cleanup once replacements are complete.
- Relationship type mutation and announcement-template mutation flows need to remain developer-only and must not be reintroduced to the admin slash surface.

---

## UX problems found (current state)

### 1) The `/admin` tree is unified, but the internals are still mixed

- The top-level IA is now coherent, but several handlers still delegate into older helper flows in `relationship_cog.py`.
- Entry-point denial states are standardized, while downstream result messages are still inconsistent.
- Some admin actions still feel like thin wrappers over internal tooling rather than polished moderator workflows.

### 2) Guidance is still not fully guided

- The new `/admin` tree exists, but most actions still depend on direct slash parameters instead of guided selects and previews.
- The older quick-action/dashboard path in `relationship_cog.py` is still unfinished and should either be completed or replaced.
- Error states do not always suggest the next best follow-up action.

### 3) Discoverability is better, but not solved

- Naming is now more task-oriented, but request workflows still depend on moderators knowing request IDs.
- Relationship type viewing still exposes internal type keys directly.
- Config management still speaks in env vars rather than server outcomes.

### 4) Safety and confirmation UX is still uneven

- Destructive actions exist:
  - restart
  - clear relationship history
- These actions now use confirmation, but their preflight previews are still uneven.

### 5) Auditability is improved, but not complete

- Entry-point responses now include audit IDs.
- Not every delegated helper response includes a consistent audit token, action key, or shared embed formatting.

---

## Complete overhaul TODO (prioritized)

## Phase 0 - Product definition and UX contract

- [x] Define one unified admin IA for slash commands (root group: `/admin ...`).
- [x] Freeze an initial response style guide in code:
  - consistent embed theme
  - consistent success/error titles
  - consistent footer fields (`Reason Code`, `Action`, `Audit ID`)
- [ ] Define permission model doc for all admin commands (administrator vs role/user allowlists).
- [ ] Define safety levels per action: read-only, reversible write, destructive write.

## Phase 1 - Command architecture redesign

- [x] Replace fragmented commands with task-based subcommands using discord.py app command groups:
  - `/admin restart`
  - `/admin config view`
  - `/admin config set`
  - `/admin relationship create`
  - `/admin relationship approve`
  - `/admin relationship request-view`
  - `/admin relationship request-update`
  - `/admin relationship user-view`
  - `/admin relationship user-clear-history`
  - `/admin relationship-type list`
- [x] Retire legacy admin command names from runtime registration.
- [x] Add command-level cooldowns where spam could be disruptive (especially restart/config).
- [ ] Remove obsolete legacy admin command decorators and dead compatibility scaffolding once the replacement flows are complete.

## Phase 2 - Interaction model and guided flows

- [ ] Implement real guided views for admin workflows in the new `/admin ...` surface.
- [x] Add guided selectors for common relationship admin tasks:
  - user-based view/clear flows
  - relationship-type removal flow
  - latest-request approve/update flows
  - request-ID-specific view/update/approve flows
- [ ] Decide whether to complete or remove the older `_build_admin_quick_action_view` path.
- [ ] Build reusable component toolkit:
  - user picker select
  - relationship type select
  - request ID picker
  - confirmation view with `Confirm` / `Cancel`
- [ ] Add preflight validation screens before write actions:
  - show parsed inputs
  - show expected side effects
  - show fallback/cancel path
- [x] Make all destructive actions require explicit confirmation.
- [x] Add a moderator-facing in-app help surface for the `/admin ...` tree:
  - `/admin help`, or
  - equivalent embedded help/empty-state guidance built into the command flows

## Phase 3 - Response quality and consistency

- [x] Add shared admin response helpers.
- [x] Standardize the main downstream relationship-admin helper responses to embeds with the shared helper.
- [ ] Ensure every admin response includes:
  - action key
  - reason code
  - audit token
- [ ] Add next suggested command hints in error states.
- [ ] Add empty-state UX for view commands.
- [ ] Define which destructive actions should emit staff-visible audit log messages and what fields those messages include.

## Phase 4 - Autocomplete, defaults, and smart parameter handling

- [ ] Add autocomplete for every string parameter that maps to known enums or IDs.
- [ ] Ensure request-id autocomplete can scope by selected user and recent context.
- [ ] Add abuse/performance guardrails for autocomplete-heavy admin flows where request or user history can grow large.
- [ ] Add safer defaults:
  - hide advanced options unless needed
  - infer sensible defaults only when unambiguous
- [ ] Validate parameter combinations with specific, actionable errors.

## Phase 5 - Config UX overhaul

- [x] Replace env-var-first UX with task cards/categories:
  - Channels
  - Permissions
  - Relationship behavior
  - Announcements/templates (developer-managed; read-only hints only for moderators)
  - Runtime/safety
- [x] Show current + pending value and impact summary before save.
- [x] Add validate-only mode.
- [ ] Add rollback helpers:
  - reset single setting
  - reset category
- [x] Keep sensitive values fully redacted.

## Phase 6 - Reliability, observability, and moderation workflows

- [ ] Generate an audit ID for every admin operation and include it in:
  - ephemeral response
  - structured logs
  - optional admin-log channel post for destructive actions
- [ ] Add metrics hooks (command usage, failures by reason code, aborts at confirmation).
- [ ] Add optional dual-control mode for high-risk commands.
- [x] Add cooldowns and throttling for `/admin restart` and `/admin config set`.
- [ ] Define an operational audit trail destination and retention expectation for moderator-facing admin events.

## Phase 7 - Accessibility and clarity polish

- [ ] Normalize wording and labels for non-technical moderators.
- [ ] Ensure color and emoji are not sole conveyors of state.
- [ ] Keep embed field lengths and mobile readability constraints in mind.
- [ ] Add plain-language examples for each admin command in help output.

## Phase 8 - Rollout and docs

- [x] Update `README.md` to document the new `/admin ...` command tree.
- [ ] Add operator migration notes for moderators.
- [ ] Add release notes / changelog entry for the admin command migration.
- [ ] Add a permissions matrix for `/admin ...` subcommands to the project docs.
- [ ] Add a short rollback plan in case moderator adoption of the new `/admin ...` UX causes operational friction.

## Phase 9 - Testing and codebase cleanup

- [ ] Add focused tests for every `/admin ...` subcommand entrypoint:
  - allow/deny behavior
  - validation behavior
  - destructive confirmation behavior
  - autocomplete behavior
- [ ] Add registration tests proving legacy admin commands are no longer synced.
- [ ] Add integration coverage for the new admin command tree in bot startup/setup.
- [ ] Define final ownership boundaries between:
  - `bot/cogs/admin_cog.py`
  - `bot/cogs/admin_setup_cog.py`
  - `bot/cogs/relationship_cog.py`
  - shared utilities/services
- [ ] Remove or move leftover admin-only logic from `relationship_cog.py` once the new `/admin ...` handlers own the UX fully.
- [ ] Remove or repurpose `admin_setup_cog.py` after the replacement config UX is complete.
- [ ] Add a short non-goals section so the overhaul does not expand into unrelated moderation-platform work.

---

## Suggested implementation checklist by file

- [x] Add new command group module in `bot/cogs/admin_cog.py`.
- [x] Add shared admin interaction utilities in `bot/utils/admin_ui.py`.
- [x] Wrap restart UX in the new `/admin restart` flow.
- [ ] Refactor existing admin handlers in `bot/cogs/relationship_cog.py` into smaller service-bound handlers or move them into `admin_cog.py`.
- [ ] Refactor `bot/cogs/admin_setup_cog.py` into moderator-facing config workflows instead of env-var-first flows.
- [x] Add shared confirmation/preflight components for destructive admin actions.
- [ ] Add tests specifically for `bot/cogs/admin_cog.py` coverage beyond the current basic entrypoint checks.

---

## Definition of done (DoD)

- [ ] 100% admin commands follow unified naming and embed style.
- [ ] 100% write/destructive actions have consistent preflight + confirmation.
- [ ] 100% admin responses include reason code + audit ID.
- [x] Legacy admin aliases are removed from runtime registration.
- [ ] Moderator usability test: top 5 admin tasks can be completed without external docs.

---

## Next recommended work

These are the highest-value next steps from the current state:

- [ ] Normalize downstream relationship-admin responses in `bot/cogs/relationship_cog.py` to the shared admin embed/audit format.
- [ ] Finish auditing the remaining admin helper responses for shared embed/audit coverage.
- [ ] Expand guided selectors and confirmation views across the remaining `/admin relationship ...` workflows that still rely on raw slash parameters.
- [ ] Normalize preflight previews across destructive actions:
  - `/admin relationship user-clear-history`
  - `/admin restart`
- [x] Refactor `/admin config ...` away from env-var naming toward moderator-facing categories.
- [x] Add cooldowns and/or throttling for `/admin restart` and `/admin config set`.
- [x] Update `README.md` with the new `/admin ...` command tree.
- [ ] Plan the final cleanup pass that removes old admin-only logic from `relationship_cog.py` and replaces `admin_setup_cog.py`.

---

## Execution tracker (next implementation PRs)

Use this as the immediate engineering queue so the plan turns into code quickly.

- [x] PR-1: Add shared admin response helpers (embed factory + error/success schemas + audit ID generator).
- [x] PR-2: Introduce `/admin` command group as the active admin surface and retire legacy admin command registration.
- [x] PR-3: Normalize the main downstream relationship-admin responses and destructive confirmations to the shared admin embed/audit format.
- [ ] PR-4: Implement guided component views for `/admin relationship ...` actions, including request-ID-specific flows, and retire the old no-op quick-action path.
- [x] PR-5: Add mandatory confirmation view + baseline preflight preview for destructive operations.
- [x] PR-6: Refactor config admin UX into moderator-facing categories and add validate-only mode.
- [ ] PR-7: Add telemetry hooks, throttles, and structured moderation log events for admin actions.
- [ ] PR-8: Ship updated operator docs for the new `/admin ...` command tree.
- [ ] PR-9: Remove leftover legacy admin-only code paths and finalize ownership boundaries across admin cogs/services.
