# adoption_bot

Modular Discord bot foundation using **latest discord.py** conventions, targeted for an 18+ NSFW pet play community.

## Run locally

1. Create and activate a virtual environment.
2. Install dependencies:
   - `pip install -e .[dev]`
3. Set required env vars:
   - `DISCORD_BOT_TOKEN`
   - `RESTART_ADMIN_USER_IDS`
   - `RESTART_ADMIN_ROLE_IDS`
   - Optional: `COMMAND_GUILD_ID` (for instant per-guild slash command registration in development)
   - Optional: `RELATIONSHIPS_DB_PATH` (SQLite path for relationship triple storage; default `relationships.sqlite3`)
   - Optional: `RELATIONSHIP_REQUESTS_CHANNEL_ID` (channel where interactive relationship request messages are posted)
   - Optional: `RELATIONSHIP_DASHBOARD_CHANNEL_ID` (channel where `/relationship_dashboard` posts the static dashboard)
4. Start bot:
   - `python -m bot.main`

## Current implemented features (Phase 1 complete)

- `/ping` slash command for bot health/latency checks.
- `/restart` admin-only command with:
  - deny-by-default authorization via user ID and/or role ID allowlists,
  - restart in-progress guard,
  - graceful bot close,
  - supervised restart signal via process exit code `85`.
- `/admin_setup` admin-only runtime override flow using Discord UI:
  - variable picker dropdown,
  - modal input for value update/removal,
  - persisted overrides in JSON.
- Startup online status posting (when `STATUS_CHANNEL_ID` is configured).
- Persistent status-message update behavior (edits existing status message when possible, creates replacement when needed).
- Typed config loader + runtime override validation.
- Structured logging to stream + local file.
- Unit test suite with coverage gate (currently passing at 80%+ requirement).
- Graph/triple relationship system (Phase 3) with directional edges, reverse-edge pairing, and pending/accepted/rejected lifecycle.
- Relationship user workflows are consolidated under `/relationship` with an `action` selector (`create`, `accept`, `reject`, `cancel`, `end`, `view`) plus contextual options.
- Admin relationship workflows are consolidated under `/admin_relationship` with an `action` selector (`debug`, `edit`, `reset_user`, `type_upsert`, `type_remove`, `type_list`).
- Relationship requests now use short IDs (`REL-000001` style) and admin editing can resolve pending requests by initiator+target users instead of requiring an ID.

## Slash command registration mode

- If `COMMAND_GUILD_ID` is set, the bot syncs slash commands directly to that guild for faster updates.
- If `COMMAND_GUILD_ID` is unset, the bot falls back to global slash command sync.

Example:

```bash
export COMMAND_GUILD_ID=1435764651072688293
```

## Runtime config overrides

- `/admin_setup` lets authorized admins choose a config key from a dropdown and set/remove an override value via modal input.
- Overrides are persisted in `runtime_overrides.local.json` (ignored by git).
- You can customize this file path with `BOT_RUNTIME_OVERRIDES_FILE=/path/to/file.json`.
- Overrides take precedence over process environment values.

Overrideable keys:

- `DISCORD_BOT_TOKEN`
- `STATUS_CHANNEL_ID`
- `COMMAND_GUILD_ID`
- `RESTART_ADMIN_USER_IDS`
- `RESTART_ADMIN_ROLE_IDS`
- `LOG_LEVEL`
- `SHUTDOWN_GRACE_SECONDS`
- `RELATIONSHIPS_DB_PATH`
- `RELATIONSHIP_REQUESTS_CHANNEL_ID`
- `RELATIONSHIP_UPDATES_CHANNEL_ID`
- `RELATIONSHIP_DASHBOARD_CHANNEL_ID`

## Legacy DB import prep (old schema -> new relationship graph)

When importing from an old SQLite database, this bot only needs the legacy `adoption_relationships` table to reconstruct active owner/pet links.

- Imported rows: active relationships (`end_time IS NULL` and status not in `ended/deleted/rejected`).
- Skipped rows: ended/deleted/rejected history and duplicates already present in the new DB.
- Output shape: each imported legacy row becomes a paired `owns_pet` + `owned_by` relationship in the new `relationships` table, both in `accepted` status with import metadata.

### Field-level mapping (what we keep vs drop)

From legacy `adoption_relationships`:

| Legacy field | Keep? | New location / behavior |
| --- | --- | --- |
| `id` | ✅ keep (as metadata) | Stored as `metadata.legacy_relationship_id` on both new rows. |
| `owner_id` | ✅ keep | Becomes `subject_id` on `owns_pet` row and `object_id` on reverse row. |
| `pet_id` | ✅ keep | Becomes `object_id` on `owns_pet` row and `subject_id` on reverse row. |
| `start_time` | ✅ keep | Converted from epoch to UTC ISO and used for `created_at`/`confirmed_at`. |
| `end_time` | ✅ keep (filter only) | Used only to decide active vs historical; not written to new schema. |
| `status` | ✅ keep (filter only) | Used only to skip `ended/deleted/rejected`; not written directly. |
| `reminder_sent` | ❌ drop | Not used by the new relationship graph model. |

From all other legacy tables in the old DB dump (`pending_history_edits`, `user_profiles`, `playroom_activity`, `gagged`, `binds`, `playroom_message_stats`, `certification_results`, `paw_points`, `paw_points_history`, `deleted_relationships`, `message_counts`, `invite_joins`, `kink_quiz_results`, `relationship_pairs`, `word_restrictions`, `word_restriction_settings`, `word_restriction_excluded_channels`):

- ❌ **Dropped for this migration path** (not required by the new relationship graph import).
- If any of this data is needed later, it should be migrated through dedicated feature-specific importers, not the relationship importer.

Run the importer:

```bash
python -m bot.tools.import_legacy_relationships /path/to/legacy.sqlite3 --target-db /path/to/relationships.sqlite3
```

## systemd deployment notes for `/restart`

When `/restart` is used by an authorized admin, the bot performs a graceful shutdown and then exits with a dedicated non-zero code (`85`). This lets systemd relaunch the process even if your service uses `Restart=on-failure`.

Recommended service file settings:

```ini
[Service]
WorkingDirectory=/home/ubuntu/adoption_bot
ExecStart=/home/ubuntu/adoption_bot/venv/bin/python -m bot.main
EnvironmentFile=/home/ubuntu/adoption_bot/.env
Restart=on-failure
RestartSec=2
```

After editing a unit file, always run:

```bash
sudo systemctl daemon-reload
sudo systemctl restart adoption-bot
sudo systemctl status adoption-bot
```

## Next phase prep (Phase 2 priorities)

1. Add centralized app-command error handling and consistent user-safe error responses.
2. Expand audit logging for all sensitive/admin commands (who, where, action, outcome, reason code).
3. Add lifecycle status coverage for shutdown-complete and crash-recovery semantics.
4. Add bounded retry/backoff for status channel send/edit operations.
5. Add operator-facing docs for production runbooks (restart troubleshooting, override rollback, incident flow).
6. Begin moderation/domain modules for server workflows while keeping cog/service boundaries clean.
