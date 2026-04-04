# Admin Slash Commands Overhaul TODO

## Scope audited

Current admin-facing slash commands in this repo:

- `/restart`
- `/admin_setup`
- `/admin_relationship`
- `/admin_relationship_type`
- `/admin_relationship_request`
- `/admin_relationship_user`

Commands were reviewed from:

- `bot/cogs/restart_cog.py`
- `bot/cogs/admin_setup_cog.py`
- `bot/cogs/relationship_cog.py`

---

## Command-by-command UX audit notes

### `/restart`

- Good:
  - Has explicit authorization checks and reason codes.
  - Uses structured embed responses for allow/deny/failure.
- Gaps to address:
  - No second confirmation step before a disruptive action.
  - No explicit cooldown/throttle for repeated attempts.
  - No operation/audit ID shown back to moderator.

### `/admin_setup`

- Good:
  - Uses modal input and validation.
  - Keeps sensitive values hidden.
- Gaps to address:
  - UX is keyed to env var names (implementation language) instead of moderator tasks.
  - No grouped settings categories for faster navigation.
  - No explicit preview of impact before saving.
  - No rollback/reset UX from the same interaction flow.

### `/admin_relationship`

- Good:
  - Supports action autocomplete and a dashboard/help mode.
  - Provides a single entrypoint for high-level actions.
- Gaps to address:
  - Quick action view is effectively disabled (`_build_admin_quick_action_view` returns `None`).
  - Only two actions are currently exposed in the admin choices list, despite broader admin helper surface.
  - Validation errors are mostly text-only and not always actionable.

### `/admin_relationship_type`

- Good:
  - Includes choices and preset templates for add flow.
  - Supports autocomplete for type values.
- Gaps to address:
  - Remove/list flows are less guided than add.
  - No dry-run preview for type changes.
  - No standardized confirmation UX for destructive remove actions.

### `/admin_relationship_request`

- Good:
  - Has clear view vs update action model.
  - Supports attribute and value choices.
- Gaps to address:
  - Request resolution can rely on “latest request” fallback, which can be ambiguous for moderators.
  - No preflight summary before updates are applied.
  - No persistent action token for cross-team audit references.

### `/admin_relationship_user`

- Good:
  - Separates read (`view`) from destructive (`clear_history`) behavior.
- Gaps to address:
  - Clear-history flow should enforce standardized explicit confirmation and impact preview.
  - No post-action “next steps” guidance if staff need to restore/recreate records.

---

## UX problems found (current state)

### 1) Admin surface is fragmented and inconsistent

- Admin relationship workflows are split across 4 different commands plus an internal dashboard pattern.
- Permission-denied responses vary in tone/format between commands.
- Some commands return rich embeds, others plain text.

### 2) Guidance is present but not fully “guided”

- `/admin_relationship` supports a dashboard/help mode, but the quick-action view function currently returns `None`, so no real guided controls are attached.
- Error messages often state missing parameters but do not suggest the next best action (e.g., clickable follow-up path).

### 3) Discoverability and information architecture issues

- Naming is implementation-centric (`admin_relationship_request`, `admin_relationship_user`) rather than task-centric.
- A lot of optional parameters appear at once, creating cognitive overload.
- Users must know correct action strings and request IDs before they can complete workflows quickly.

### 4) Safety/confirmation UX is uneven

- Destructive operations exist (e.g., clear relationship history, removing type), but confirmation patterns are not standardized.
- Bulk-impact operations do not consistently include preview/impact summaries before execution.

### 5) Runtime config editing UX can be safer and clearer

- `/admin_setup` is variable-oriented rather than task-oriented (admins think in outcomes, not env var names).
- No grouped categories, no inline “what this changes” summary, no dry-run validation before save.

### 6) Auditability exists in logs, but user-facing traceability is weak

- Commands emit logs, but user confirmations rarely include a stable operation ID that staff can share in moderation channels.

---

## Complete overhaul TODO (prioritized)

## Phase 0 — Product definition and UX contract

- [ ] Define one unified admin IA for slash commands (recommended root group: `/admin ...`).
- [ ] Freeze a response style guide:
  - consistent embed theme
  - consistent success/error titles
  - consistent footer fields (`Reason Code`, `Action`, `Audit ID`)
- [ ] Define permission model doc for all admin commands (administrator vs role/user allowlists).
- [ ] Define “safety levels” per action: read-only, reversible write, destructive write.

## Phase 1 — Command architecture redesign

- [ ] Replace fragmented commands with task-based subcommands using discord.py app command groups (latest `discord.py` style):
  - `/admin restart`
  - `/admin config view`
  - `/admin config set`
  - `/admin relationship create`
  - `/admin relationship approve`
  - `/admin relationship request view`
  - `/admin relationship request update`
  - `/admin relationship user view`
  - `/admin relationship user clear-history`
  - `/admin relationship-type add|remove|list`
- [ ] Keep legacy command names as compatibility shims with deprecation warnings for 1–2 release cycles.
- [ ] Add command-level cooldowns where spam could be disruptive (especially restart/config).

## Phase 2 — Interaction model and guided flows

- [ ] Implement real guided views for admin workflows (finish/replace `_build_admin_quick_action_view`).
- [ ] Build reusable component toolkit:
  - user picker select
  - relationship type select
  - request ID picker (scoped by user)
  - confirmation view with “Confirm” / “Cancel”
- [ ] Add preflight validation screen before write actions:
  - show parsed inputs
  - show expected side effects
  - show fallback/cancel path
- [ ] Make all destructive actions require explicit confirmation step.

## Phase 3 — Response quality and consistency

- [ ] Standardize all responses to embeds with a shared helper.
- [ ] Include consistent machine-readable fields in every admin response:
  - action key
  - reason code
  - audit token
- [ ] Add “next suggested command” hint in error states.
- [ ] Add empty-state UX for view commands (what to do next if no data exists).

## Phase 4 — Autocomplete, defaults, and smart parameter handling

- [ ] Add autocomplete for every string parameter that maps to known enums/IDs.
- [ ] Ensure request-id autocomplete can scope by selected user and recent context.
- [ ] Add safer defaults:
  - hide advanced options unless needed
  - infer sensible defaults only when unambiguous
- [ ] Validate parameter combinations with specific, actionable errors.

## Phase 5 — Config UX overhaul (`/admin_setup` replacement)

- [ ] Replace env-var-first UX with task cards/categories:
  - Channels
  - Permissions
  - Relationship behavior
  - Announcements/templates
  - Runtime/safety
- [ ] Show current + pending value and impact summary before save.
- [ ] Add “validate only” mode.
- [ ] Add rollback helpers:
  - reset single setting
  - reset category
- [ ] Keep sensitive values fully redacted.

## Phase 6 — Reliability, observability, and moderation workflows

- [ ] Generate an audit ID for every admin operation and include it in:
  - ephemeral response
  - structured logs
  - optional admin-log channel post for destructive actions
- [ ] Add metrics hooks (command usage, failures by reason code, aborts at confirmation).
- [ ] Add optional dual-control mode for high-risk commands (e.g., restart requires second approver role).

## Phase 7 — Accessibility and clarity polish

- [ ] Normalize wording and labels for non-technical moderators.
- [ ] Ensure color + emoji are not sole conveyors of state.
- [ ] Keep embed field lengths and mobile readability constraints in mind.
- [ ] Add plain-language examples for each admin command in help output.

## Phase 8 — Migration and rollout

- [ ] Ship behind feature flag: `ADMIN_COMMANDS_V2_ENABLED`.
- [ ] Run internal moderator beta with telemetry collection.
- [ ] Publish migration guide from old commands to new command map.
- [ ] Remove deprecated commands after adoption window.

---

## Suggested implementation checklist by file

- [ ] Add new command group module (e.g., `bot/cogs/admin_cog.py`) and shared response helpers.
- [ ] Refactor existing admin handlers in `bot/cogs/relationship_cog.py` into smaller service-bound handlers.
- [ ] Refactor `bot/cogs/admin_setup_cog.py` into task-based config workflows.
- [ ] Keep restart business logic in `bot/services/restart_service.py`, but wrap UX in new `/admin restart` flow.
- [ ] Add shared admin interaction utilities (validation, audit IDs, standardized embeds).

---

## Definition of done (DoD)

- [ ] 100% admin commands follow unified naming and embed style.
- [ ] 100% write/destructive actions have preflight + confirmation.
- [ ] 100% admin responses include reason code + audit ID.
- [ ] Legacy aliases still function with deprecation notice.
- [ ] Moderator usability test: top 5 admin tasks can be completed without external docs.

---

## Execution tracker (next implementation PRs)

Use this as the immediate engineering queue so the plan turns into code quickly.

- [ ] PR-1: Add shared admin response helpers (embed factory + error/success schemas + audit ID generator).
- [ ] PR-2: Introduce `/admin` command group and compatibility aliases for existing admin commands.
- [ ] PR-3: Implement guided component views for relationship admin actions (replace current no-op quick action view).
- [ ] PR-4: Add mandatory confirmation view + preflight preview for destructive operations.
- [ ] PR-5: Refactor config admin UX into task-based categories and add validate-only mode.
- [ ] PR-6: Add telemetry hooks and structured moderation log events for admin actions.
- [ ] PR-7: Ship migration docs, deprecation notices, and feature-flag rollout toggles.
