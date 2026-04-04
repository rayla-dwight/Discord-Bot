# Security Notes

## Threat model summary

- **Primary risk:** unauthorized use of privileged commands (`/restart`, `/admin_setup`, admin relationship commands).
- **Secondary risk:** operator misconfiguration causing service interruption or unsafe runtime behavior.
- **Tertiary risk:** insufficient audit data during moderation or incident response.

## Permission model

- `/restart` is deny-by-default and uses explicit allowlists:
  - `RESTART_ADMIN_USER_IDS`
  - `RESTART_ADMIN_ROLE_IDS`
- `/admin_setup` is restricted to:
  - guild administrators, or
  - actors passing restart-admin authorization checks.
- Relationship admin workflows (`/admin_relationship`, `/admin_relationship_type`, `/admin_relationship_request`, `/admin_relationship_user`) should be limited to trusted staff roles through Discord role permissions and command governance.

## Data handling and persistence

- Runtime overrides are stored locally in JSON and validated before acceptance.
- Relationship state is persisted in SQLite with explicit request status lifecycle (`pending`, `accepted`, `rejected`).
- Legacy relationship imports intentionally scope to relationship data only; unrelated historical tables are excluded.

## Audit and traceability

- Restart command emits structured audit events with reason codes.
- Admin setup logs authorization and validation failures.
- Command error handling emits correlation IDs for incident triage.
- Relationship moderation and request actions should be monitored for unauthorized interaction attempts and stale-request activity.

## Operational safeguards

- Restart flow guards duplicate in-flight restart attempts.
- Status updates use bounded retry/backoff behavior for transient Discord HTTP failures.
- Relationship request actions rely on persistence re-checks to avoid duplicate finalization from repeated component interactions.
