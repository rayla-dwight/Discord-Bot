# Security Notes

## Threat model summary

- Primary risk: unauthorized administrative control over bot restart or runtime config.
- Secondary risk: accidental misconfiguration causing service outage.
- Tertiary risk: insufficient auditability during incidents.

## Permission policy

- `/restart` is deny-by-default.
- Access is granted only to users/roles listed in `RESTART_ADMIN_USER_IDS` and `RESTART_ADMIN_ROLE_IDS`.
- `/admin_setup` is restricted to:
  - guild administrators, or
  - principals that pass restart admin policy checks.

## Audit and traceability

- Restart command logs structured audit events with decision codes.
- Admin setup logs authorization denials and override validation failures with reason codes.
- App command global error handler emits correlation IDs to support incident tracing.

## Operational safeguards

- Restart operations guard against duplicate in-flight restarts.
- Status operations retry transient Discord HTTP failures with bounded backoff.
- Runtime overrides are persisted to a local JSON file and validated before acceptance.
