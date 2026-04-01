# Operations Runbook

## Deploy checklist

1. Confirm environment values are set (`DISCORD_BOT_TOKEN`, `STATUS_CHANNEL_ID`, `RESTART_ADMIN_USER_IDS`/`RESTART_ADMIN_ROLE_IDS`).
2. Review `runtime_overrides.local.json` if present and remove stale overrides.
3. Restart the service manager unit (systemd/supervisor) and verify process comes up cleanly.
4. Confirm `/ping` responds in the command scope guild.

## Restart verification

1. Execute `/restart` from an authorized admin account.
2. Confirm ephemeral "Restart authorized" response appears.
3. Check logs for:
   - `audit.command.restart.approved`
   - `audit.command.restart.execution`
4. Validate bot process exits with restart exit code `85` and is relaunched by the service manager.
5. Confirm status message updates from online -> restarting -> online after relaunch.

## Roll back runtime overrides

1. Run `/admin_setup`.
2. Select the overridden key.
3. Submit an empty value to clear the override.
4. Re-run `/restart` if required to apply runtime-sensitive values.

## Incident diagnostics

- Check logs for `correlation_id` emitted by app command error handling.
- Review restart audit codes:
  - `NOT_AUTHORIZED`
  - `RESTART_IN_PROGRESS`
  - `ANNOUNCE_FAILED`
  - `SHUTDOWN_FAILED`
  - `RESTART_INITIATED`
- Review admin setup validation codes:
  - `UNKNOWN_OVERRIDE_KEY`
  - `EMPTY_TOKEN`
  - `INVALID_INT_VALUE`
  - `INVALID_INT_SET`
