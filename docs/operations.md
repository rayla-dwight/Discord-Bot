# Operations Runbook

## Deploy checklist

1. Confirm required environment values exist: `DISCORD_BOT_TOKEN`, `COMMAND_GUILD_ID`, `RESTART_ADMIN_USER_IDS`, `RESTART_ADMIN_ROLE_IDS`.
2. Confirm `COMMAND_GUILD_ID` points to the private server where slash commands should be registered.
3. Review `runtime_overrides.local.json` (or `BOT_RUNTIME_OVERRIDES_FILE`) and remove stale emergency overrides.
4. Confirm Graphviz is installed on the host and `dot -V` succeeds.
5. Restart the process manager unit and verify clean startup logs.
6. Check startup logs for the family-tree runtime check result.
7. Confirm `/ping` responds from an expected guild context.
8. If relationship workflows are enabled, verify configured channels are accessible by the bot:
   - `RELATIONSHIP_REQUESTS_CHANNEL_ID`
   - `RELATIONSHIP_UPDATES_CHANNEL_ID`
   - `RELATIONSHIP_DASHBOARD_CHANNEL_ID`

## Admin permissions matrix

| Surface | Expected operator |
| --- | --- |
| `/admin restart` | Allowlisted restart admins only (`RESTART_ADMIN_USER_IDS` / `RESTART_ADMIN_ROLE_IDS`) |
| `/admin config ...` | Guild administrators or restart-authorized staff |
| `/moderator relationship ...` | Trusted staff/moderators in the command guild; admins also inherit access |
| `/moderator relationship-type list` | Trusted staff/moderators; admins also inherit access |
| `/relationship_dashboard` | Trusted staff responsible for dashboard/channel setup |

Treat Discord role permissions as the first gate and the bot-side allowlists as the second gate for restart/config actions.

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
8. If `/family_tree` is enabled for operators, run one `/family_tree` command and confirm an image is attached successfully.

## Family tree verification

1. Run `dot -V` on the host.
2. Restart the bot and confirm logs include the family-tree runtime check.
3. Run `/family_tree` for a user with at least one accepted relationship.
4. Confirm the bot sends a PNG attachment rather than only text fallback.
5. If rendering fails, treat it as a deployment issue, not an optional feature regression.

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

## Schema and deploy migration notes

- The relationship database keeps the paired forward/reverse row model for this roadmap.
- Newer deployments backfill additive columns such as `request_id`, `initiator_id`, lifecycle audit fields, and typed relationship config snapshots on startup.
- Expiration policy is expire-in-place:
  - temporary rows become `expired`,
  - historical confirmation/audit fields remain available,
  - rows are not deleted automatically during normal cleanup.
- Before deploying schema-affecting changes:
  1. stop the service or ensure only one bot instance is writing,
  2. back up `relationships.sqlite3`,
  3. deploy code,
  4. start the bot and watch startup logs for migration/backfill errors.

## Rollback guidance

1. Stop the service.
2. Restore the previous application revision.
3. Restore the last known-good `relationships.sqlite3` backup if the newer schema/data shape is incompatible with the old revision.
4. Restore `runtime_overrides.local.json` if the rollback should also revert emergency config changes.
5. Start the service and run:
   - `/ping`
   - `/relationship action:view`
   - `/admin config view`
6. If the rollback was triggered by restart/config issues, re-run the restart verification checklist.

## Moderator audit trail policy

- Recommended destination: the configured relationship updates channel or a dedicated locked moderator log channel.
- Retention expectation: keep bot-visible moderation/audit posts for at least the same window as operational incident logs.
- Staff-visible logging should exist for:
  - request `report` escalations,
  - destructive admin relationship actions,
  - admin request status changes,
  - user history clears,
  - restart/config actions that materially change runtime behavior.

## Release notes snapshot

Current operator-facing runtime includes:
- split `/admin ...` and `/moderator ...` surfaces with distinct operator and moderator responsibilities,
- managed restart flow with exit code `85`,
- relationship request moderation/report escalation,
- managed ephemeral cleanup,
- Graphviz-backed `/family_tree`,
- relationship lifecycle audit fields and typed relationship config behavior.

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
