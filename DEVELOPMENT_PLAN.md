# Production Development Plan: Modular Discord Bot (Python)

> Framework target: **latest `discord.py` app commands** architecture, while keeping service boundaries compatible with Pycord-style patterns.

## 1) High-Level Architecture Overview

### Core Components

- **Bot bootstrap (`bot/main.py`)**
  - Initializes logging, config, and Discord client.
  - Registers lifecycle hooks (`on_ready`, graceful shutdown path).
  - Loads cogs dynamically from `bot/cogs/`.

- **Cogs layer (`bot/cogs/`)**
  - Owns Discord-facing concerns only:
    - Slash command definitions.
    - Input parsing/validation at command boundary.
    - Interaction responses and ephemeral/public message behavior.
  - Calls services to execute business operations.
  - Contains zero orchestration logic beyond request/response flow.

- **Services layer (`bot/services/`)**
  - Owns reusable business logic independent of Discord command objects.
  - Consumes plain Python primitives/dataclasses and returns structured results.
  - Includes:
    - `status_service.py` for status reporting.
    - `restart_service.py` for secure restart orchestration.

- **Utils layer (`bot/utils/`)**
  - Shared, cross-cutting helpers:
    - Config parsing/validation.
    - Logger factory.
    - Authorization helper functions.
    - Shutdown helper primitives.

### Interaction Pattern

1. User invokes slash command in Discord.
2. Cog receives interaction and validates immediate command-shape inputs.
3. Cog delegates to service with minimal, typed context (guild/user/channel IDs and request metadata).
4. Service runs business logic and returns a result object (`success`, `reason`, `audit_fields`, etc.).
5. Cog formats result into Discord response.
6. Logging/audit events are emitted in both cog boundary and service boundary.

---

## 2) Project Structure (Detailed)

```text
bot/
  __init__.py
  main.py                        # Entrypoint; bootstraps config, logging, client, cog loading

  cogs/
    __init__.py
    ping_cog.py                  # /ping command; health-latency style response only
    restart_cog.py               # /restart command; permission gate + service call + ack UX
    status_cog.py                # Optional admin/manual status command hooks (future)

  services/
    __init__.py
    status_service.py            # Startup/shutdown/offline/online channel notifications
    restart_service.py           # Restart intent workflow, authorization checks, graceful shutdown trigger

  utils/
    __init__.py
    config.py                    # Env var loading, schema validation, typed settings object
    logger.py                    # Structured logger setup (formatters, levels, contextual fields)
    permissions.py               # Admin ID/role matching helpers, reusable guard logic
    shutdown.py                  # Graceful shutdown helpers/signals; timeout and close sequencing
    discord_format.py            # Shared embed/text formatting helpers for consistent UX

  models/
    __init__.py
    service_results.py           # Typed result objects used between cogs and services

  infra/
    systemd/
      adoption-bot.service       # Example systemd unit for supervised restarts
    docker/
      Dockerfile                 # Container image definition
      compose.yaml               # Optional runtime config and restart policy example

  tests/
    test_permissions.py          # Permission edge cases
    test_restart_service.py      # Restart flow and deny/allow paths
    test_status_service.py       # Status message behavior
    test_ping_cog.py             # Command boundary behavior and response expectations

  docs/
    architecture.md              # Stable architecture reference
    operations.md                # Runbook: deploy/restart/troubleshoot
    security.md                  # Permission model and threat considerations
```

---

## 3) TODO List (Prioritized, Persistent)

Use this as the persistent backlog. Suggested statuses: `TODO`, `IN_PROGRESS`, `BLOCKED`, `DONE`.

## A. Core Setup

1. **[DONE] Define package skeleton and module boundaries**
   - Create directory/file scaffold (`cogs/services/utils/models/tests/docs`).
   - Dependency: none.

2. **[DONE] Implement typed config loader**
   - Add `utils/config.py` with required env validation on startup.
   - Hard-fail boot if critical env vars are missing.
   - Dependency: A1.

3. **[DONE] Add structured logging bootstrap**
   - Add JSON or consistent key/value logs with request/audit context.
   - Dependency: A1.

4. **[DONE] Build bot entrypoint + cog auto-loader**
   - Load config/logger first, then register cogs.
   - Dependency: A2, A3.

5. **[IN_PROGRESS] Add basic test harness and lint/type tooling**
   - Pytest + type checks + formatting config.
   - Dependency: A1.

## B. Command System

1. **[DONE] Implement `/ping` cog boundary only**
   - Respond with latency/ack; no business logic in cog.
   - Dependency: A4.

2. **[TODO] Add shared interaction error handler**
   - Standardize user-facing errors and internal logging.
   - Dependency: A4.

3. **[TODO] Add command audit logging middleware pattern**
   - Capture invoker, guild, channel, command, outcome.
   - Dependency: B1, B2.

## C. Status System

1. **[IN_PROGRESS] Define status message schema and templates**
   - Startup online message, planned shutdown message, crash-recovery message (if detectable).
   - Dependency: A2, A3.

2. **[DONE] Implement `status_service.py`**
   - Methods: `report_online`, `report_shutdown_start`, `report_shutdown_complete`.
   - Dependency: C1.

3. **[IN_PROGRESS] Hook lifecycle events into status service**
   - On ready → online notice.
   - Before graceful close → shutdown notice.
   - Dependency: C2, A4.

4. **[TODO] Add retry/backoff for status channel send failures**
   - Avoid blocking shutdown forever; bounded retries.
   - Dependency: C2.

## D. Restart System (Critical, Detailed)

1. **[DONE] Define restart security policy**
   - Decide allowlist model: explicit user IDs and/or role IDs.
   - Document precedence rules (deny-by-default).
   - Dependency: A2.

2. **[DONE] Implement reusable permission helper (`utils/permissions.py`)**
   - `is_restart_admin(user_id, role_ids, config) -> bool`.
   - Dependency: D1.

3. **[IN_PROGRESS] Implement `restart_service.py` contract and result types**
   - Methods:
     - `validate_restart_request(...)`
     - `begin_restart(...)`
   - Returns typed result with state transitions + audit metadata.
   - Dependency: D1, A1.

4. **[DONE] Implement graceful shutdown helper (`utils/shutdown.py`)**
   - Ordered shutdown: set draining flag → notify status → close Discord client → exit process.
   - Dependency: C2, A4.

5. **[IN_PROGRESS] Implement `/restart` cog as thin controller**
   - Validate command context and defer response.
   - Call service; map service result to Discord responses.
   - Dependency: D2, D3, D4.

6. **[DONE] Add restart in-progress guard**
   - Prevent concurrent restart commands/races.
   - Dependency: D3.

7. **[IN_PROGRESS] Add audit trail for restart attempts**
   - Log authorized/denied attempts with reason codes.
   - Dependency: D5.

8. **[TODO] Integrate external supervisor assumptions**
   - systemd/Docker policy docs and sample configs.
   - Ensure process exits with code that triggers supervisor restart.
   - Dependency: D4.

9. **[TODO] Write restart failure-mode tests**
   - Permission denies, timeout, status-channel failure, duplicate requests.
   - Dependency: D5, D6, D8.

10. **[TODO] Document operator runbook for restarts**
    - Expected Discord messages, logs, and recovery actions.
    - Dependency: D8, D9.

---

## 4) Restart System Design (Detailed)

## A. `/restart` Command Flow

1. Admin invokes `/restart` in Discord.
2. `restart_cog.py` captures interaction context (user ID, roles, guild/channel IDs).
3. Cog calls `restart_service.validate_restart_request(context)`.
4. Service evaluates permission policy and restart lock state.
5. If denied:
   - Service returns `denied` with reason.
   - Cog sends ephemeral denial response.
   - Audit log records denied attempt.
6. If allowed:
   - Cog sends immediate ack/deferred response (ephemeral by default).
   - Service enters restart state (`in_progress=True`) to block parallel attempts.
   - Service requests status broadcast (“Restart initiated by admin ...”).
   - Service triggers graceful shutdown utility.
   - Process exits; supervisor restarts process externally.

## B. Permission Validation Strategy

- **Primary model**: deny-by-default allowlist.
- Inputs:
  - `RESTART_ADMIN_USER_IDS` (comma-separated IDs)
  - `RESTART_ADMIN_ROLE_IDS` (comma-separated IDs)
- Evaluation order:
  1. If user ID explicitly allowlisted → allow.
  2. Else if any caller role intersects allowlisted roles → allow.
  3. Else deny.
- Additional guards:
  - Reject DMs (guild-only command) unless explicitly supported later.
  - Optional two-person rule (future hardening): confirmation by second admin.

## C. Service Responsibilities (`restart_service.py`)

- Own restart policy checks (or invoke permissions utility).
- Own restart state machine (`idle` → `authorized` → `draining` → `exiting`).
- Coordinate calls to status/shutdown helpers.
- Return typed service outcomes for cog rendering.
- Emit audit logs with consistent reason codes.

## D. Graceful Shutdown Sequence

1. Set global “draining” flag to reject new sensitive operations.
2. Send “restart starting” status message to configured status channel.
3. Await in-flight critical operations with timeout budget.
4. Close Discord client cleanly (`bot.close()`).
5. Flush logs if needed.
6. Exit process with supervisor-compatible code.

## E. External Supervisor Interaction

- **systemd**: `Restart=always` or `on-failure` depending on policy.
- **Docker**: `restart: unless-stopped` (or orchestrator equivalent).
- Bot never spawns a new process itself.
- Restart success criteria:
  - Process exits.
  - Supervisor starts new process.
  - New instance posts online status.

---

## 5) Configuration Plan (Environment Variables)

## Required

- `DISCORD_BOT_TOKEN`
  - Bot token for Discord authentication.

- `STATUS_CHANNEL_ID`
  - Channel ID where online/offline/restart status messages are posted.

- `RESTART_ADMIN_USER_IDS`
  - Comma-separated user IDs allowed to invoke restart.

- `RESTART_ADMIN_ROLE_IDS`
  - Comma-separated role IDs allowed to invoke restart.

## Recommended

- `LOG_LEVEL`
  - Logging verbosity (`INFO`, `DEBUG`, etc.).

- `ENVIRONMENT`
  - Runtime label (`dev`, `staging`, `prod`) for log tagging/behavior toggles.

- `SHUTDOWN_GRACE_SECONDS`
  - Max wait for graceful shutdown operations.

- `STATUS_SEND_TIMEOUT_SECONDS`
  - Timeout for sending status messages before continuing shutdown.

- `COMMAND_GUILD_IDS`
  - Optional comma-separated guild IDs for scoped command sync in non-prod.

## Optional Hardening

- `RESTART_REQUIRE_EPHEMERAL_CONFIRM`
  - Bool to require command confirmation UX before execution.

- `AUDIT_CHANNEL_ID`
  - Separate channel for sensitive action audit notifications.

---

## 6) Risks & Edge Cases

## Restart/Shutdown Failures

- **Status message send fails before shutdown**
  - Mitigation: bounded retries + timeout; proceed with shutdown and log warning.

- **Bot crashes mid-shutdown**
  - Mitigation: supervisor restarts automatically; startup posts recovery/online message.

- **Supervisor misconfigured (no restart occurs)**
  - Mitigation: deployment checklist + health monitoring + explicit ops runbook.

## Permission & Security Risks

- **Misconfigured allowlist (empty or wrong IDs)**
  - Mitigation: startup validation and warning/error policy.

- **Role hierarchy misunderstandings / spoof assumptions**
  - Mitigation: compare immutable role IDs only; avoid name-based checks.

- **Command abuse (spam restart attempts)**
  - Mitigation: cooldown + in-progress lock + audit alerts.

## Discord API/Operational Issues

- **Rate limits during status/audit posting**
  - Mitigation: retry with backoff and timeout budget.

- **Interaction expires before long-running restart ack**
  - Mitigation: defer response immediately, then follow up.

- **Command sync drift across environments**
  - Mitigation: explicit sync strategy using scoped guild IDs in non-prod.

---

## Implementation Notes for Incremental Delivery

- Deliver in thin vertical slices:
  1. Config + logging + `/ping`.
  2. Status reporting lifecycle.
  3. Restart service + permission helpers.
  4. `/restart` command wiring and tests.
  5. Operations hardening and docs.
- Keep cogs thin from day one to avoid future refactors.
- Treat restart flow as security-sensitive and test-first.
