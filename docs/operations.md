# Operations Runbook

## Deploy checklist

1. Confirm required environment values exist: `DISCORD_BOT_TOKEN`, `COMMAND_GUILD_ID`, `RESTART_ADMIN_USER_IDS`, `RESTART_ADMIN_ROLE_IDS`.
2. Confirm `COMMAND_GUILD_ID` points to the private server where slash commands should be registered.
3. Review `runtime_overrides.local.json` (or `BOT_RUNTIME_OVERRIDES_FILE`) and remove stale emergency overrides.
4. Restart the process manager unit and verify clean startup logs.
5. Confirm `/ping` responds from an expected guild context.
6. If relationship workflows are enabled, verify configured channels are accessible by the bot:
   - `RELATIONSHIP_REQUESTS_CHANNEL_ID`
   - `RELATIONSHIP_UPDATES_CHANNEL_ID`
   - `RELATIONSHIP_DASHBOARD_CHANNEL_ID`

## Restart verification

1. Execute `/admin restart` as an authorized admin.
2. Verify the confirmation prompt appears, then confirm the restart.
3. Check logs for restart audit events:
   - `audit.command.admin.restart.preflight`
   - `audit.command.admin.restart.execution`
4. Verify process exits with code `85` and the service manager relaunches it.
5. Confirm prestart hook ran and `git_pull.log` shows virtualenv activation + `git pull` before bot start.
6. Confirm bot returns online and status messaging reflects the restart lifecycle.
7. Run one relationship interaction immediately after restart (create/view/accept) to verify first-action health.

## Runtime override rollback

1. Run `/admin config view` to inspect the current category or `/admin config set` directly.
2. Clear an override with `/admin config set key:<KEY>` and no `value`.
3. Re-run `/admin restart` when a restart is required for full operational effect.

## Relationship workflow validation after deploy

1. Run `/relationship action:view` as a normal user.
2. Create a test request via `/relationship action:create user:@member`.
3. Confirm request routing behavior:
   - if `RELATIONSHIP_REQUESTS_CHANNEL_ID` is configured, a request message appears,
   - if unset, slash-command-only fallback remains available.
4. Complete the request (accept/reject/cancel) and verify state transitions.
5. Run `/relationship action:end` without a target user and confirm the member picker appears.
6. Run `/relationship action:view` and confirm pending relationships and relationship IDs are shown once each.

## Incident diagnostics

- Use `correlation_id` values from command error handling to trace related failures.
- Restart reason codes to monitor:
  - `NOT_AUTHORIZED`
  - `RESTART_IN_PROGRESS`
  - `ANNOUNCE_FAILED`
  - `SHUTDOWN_FAILED`
  - `RESTART_INITIATED`
- Admin config reason codes to monitor:
  - `UNKNOWN_CONFIG_CATEGORY`
  - `UNKNOWN_OVERRIDE_KEY`
  - `EMPTY_TOKEN`
  - `INVALID_INT_VALUE`
  - `INVALID_INT_SET`
- Relationship failures to prioritize:
  - permission mismatches,
  - channel post/edit failures,
  - stale or already-resolved request actions,
  - dashboard rehydration failures after restart.
