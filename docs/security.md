# Security Notes

## Threat model summary

- **Primary risk:** unauthorized use of privileged commands (`/admin restart`, `/admin config ...`, `/moderator relationship ...`).
- **Secondary risk:** operator misconfiguration causing service interruption or unsafe runtime behavior.
- **Tertiary risk:** insufficient audit data during moderation or incident response.

## Permission model

- `/admin restart` is deny-by-default and uses explicit allowlists:
  - `RESTART_ADMIN_USER_IDS`
  - `RESTART_ADMIN_ROLE_IDS`
- `/admin config ...` is restricted to:
  - guild administrators, or
  - actors passing restart-admin authorization checks.
- Relationship moderation workflows under `/moderator relationship ...` and `/moderator relationship-type ...` should be limited to trusted staff roles through Discord role permissions and command governance.

## Data handling and persistence

- Runtime overrides are stored locally in JSON and validated before acceptance.
- Relationship state is persisted in SQLite with explicit lifecycle outcomes (`pending`, `accepted`, `rejected`, `cancelled`, `ended`, `expired`).
- The current deployment intentionally keeps paired forward/reverse relationship rows and reconstructs logical relationship records in higher-level read paths.
- Legacy relationship imports intentionally scope to relationship data only; unrelated historical tables are excluded.

## Audit and traceability

- Admin restart emits structured audit events with reason codes.
- Admin config flows log authorization and validation failures.
- Command error handling emits correlation IDs for incident triage.
- Relationship moderation and request actions should be monitored for unauthorized interaction attempts, stale-request activity, lifecycle rewrites, and moderator report escalations.
- Report escalations and destructive admin relationship actions should be visible to staff in a dedicated moderator-facing channel or the configured relationship updates channel.

## Operational safeguards

- Restart flow guards duplicate in-flight restart attempts.
- Status updates use bounded retry/backoff behavior for transient Discord HTTP failures.
- Relationship request actions rely on persistence re-checks to avoid duplicate finalization from repeated component interactions.
- Managed ephemeral responses are cleaned up on replacement and timed expiry to reduce stale interaction clutter on moderator and user clients.
- Family tree rendering is treated as required runtime infrastructure and now performs an explicit Graphviz runtime check during startup.
