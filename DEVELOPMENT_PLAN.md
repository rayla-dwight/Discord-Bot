# Production Development Plan: Modular Discord Bot (Python)

> Framework target: **latest `discord.py` app commands** architecture.

## Current phase snapshot (as of 2026-04-01)

- **Overall status:** Phase 1 foundation is functionally complete and tested.
- **Commands live:** `/ping`, `/restart`, `/admin_setup`.
- **Architecture state:** Cog/service/utils separation is in place and covered by tests.
- **Operational state:** Restart flow supports supervisor-friendly exit and runtime config overrides.

---

## 1) High-Level Architecture Overview

### Core Components

- **Bot bootstrap (`bot/main.py`)**
  - Initializes logging, config, and Discord client.
  - Loads cogs and syncs commands (guild-scoped or global).
  - Handles startup status report and restart-requested exit behavior.

- **Cogs layer (`bot/cogs/`)**
  - Discord-facing command boundaries only.
  - Slash commands implemented:
    - `ping_cog.py` (`/ping`)
    - `restart_cog.py` (`/restart`)
    - `admin_setup_cog.py` (`/admin_setup`)

- **Services layer (`bot/services/`)**
  - `status_service.py`: persistent status-message get/create/edit semantics.
  - `restart_service.py`: authorization + restart execution orchestration.

- **Utils layer (`bot/utils/`)**
  - `config.py`: env + runtime override loading/validation.
  - `logger.py`: stream + file logging bootstrap.
  - `permissions.py`: reusable restart-admin allowlist checks.
  - `shutdown.py`: graceful close helper.

---

## 2) Persistent Backlog (Status)

Use statuses: `TODO`, `IN_PROGRESS`, `DONE`.

### A. Core Setup

1. **[DONE] Package skeleton and module boundaries**
2. **[DONE] Typed config loader with validation**
3. **[DONE] Structured logging bootstrap**
4. **[DONE] Bot entrypoint + cog auto-loader**
5. **[DONE] Test harness and coverage gate**

### B. Command System

1. **[DONE] `/ping` command boundary**
2. **[TODO] Shared interaction/app-command error handler**
3. **[IN_PROGRESS] Command audit logging pattern**
   - Restart logs exist; standardization across all sensitive commands remains.

### C. Status System

1. **[DONE] Status schema/templates baseline**
   - Online / restarting / offline messaging primitives exist.
2. **[DONE] `status_service.py` implemented**
3. **[IN_PROGRESS] Lifecycle hooks wired**
   - Startup online hook is complete.
   - Explicit shutdown-complete reporting still needs integration.
4. **[TODO] Retry/backoff for status channel failures**

### D. Restart System

1. **[DONE] Restart security policy (deny-by-default allowlist)**
2. **[DONE] Permission helper (`is_restart_admin`)**
3. **[DONE] `restart_service.py` contract + result types**
4. **[DONE] Graceful shutdown helper**
5. **[DONE] `/restart` cog thin-controller behavior**
6. **[DONE] Restart in-progress guard**
7. **[IN_PROGRESS] Restart audit trail hardening**
8. **[DONE] Supervisor interaction via dedicated restart exit code (`85`)**
9. **[IN_PROGRESS] Restart failure-mode tests expansion**
10. **[TODO] Operator runbook docs**

---

## 3) Phase 2 Execution Plan (Next)

### Priority 1 — Reliability + Ops

1. Implement shared app-command error boundary with correlation-friendly logging.
2. Add bounded retries for status send/edit operations with timeout budget.
3. Integrate shutdown-complete status report in graceful lifecycle path.
4. Expand restart failure-mode tests (status failures, close timeout, duplicate attempts under race).

### Priority 2 — Governance + Audit

5. Standardize structured audit events for all admin commands (`/restart`, `/admin_setup`).
6. Add explicit reason codes for authorization failures and config override validation failures.

### Priority 3 — Documentation + Runbooks

7. Create `docs/operations.md` with production checklist:
   - deploy,
   - restart verification,
   - rollback runtime overrides,
   - incident diagnostics.
8. Create `docs/security.md` with threat model and permission policy notes.

### Priority 4 — Domain Features

9. Design first moderation and server workflow cogs/services for the target community.
10. Keep business logic in services and Discord specifics in cogs to preserve testability.
