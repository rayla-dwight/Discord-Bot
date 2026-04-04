# adoption_bot

Modular Discord bot foundation for an 18+ NSFW pet play server, implemented with **latest `discord.py` app-command patterns**.

## Features

- `/ping` for health checks.
- `/restart` admin-only restart orchestration with:
  - deny-by-default user/role allowlists,
  - in-flight restart guard,
  - graceful shutdown path,
  - dedicated restart exit code (`85`) for supervisor relaunch.
- `/admin_setup` admin runtime configuration UI (select + modal) with persistent local overrides.
- Relationship system:
  - `/relationship` with `action` workflow (`create`, `accept`, `reject`, `cancel_request`, `end`, `view`),
  - `/admin_relationship` with administrative workflows (`debug`, `update_request`, `reset_user`, channel/template setup),
  - optional request channel posts with interactive action components (`accept`, `reject`, `report`),
  - relationship dashboard posting workflow.
- Status channel integration with persistent status-message update behavior.
- Structured logging and unit test coverage.

## Quick start

1. Create and activate a virtual environment.
2. Install dependencies:
   - `pip install -e .[dev]`
3. Configure required environment variables:
   - `DISCORD_BOT_TOKEN`
   - `COMMAND_GUILD_ID`
   - `RESTART_ADMIN_USER_IDS`
   - `RESTART_ADMIN_ROLE_IDS`
4. Optional environment variables:
   - `STATUS_CHANNEL_ID`
   - `LOG_LEVEL`
   - `SHUTDOWN_GRACE_SECONDS`
   - `RELATIONSHIPS_DB_PATH` (default: `relationships.sqlite3`)
   - `RELATIONSHIP_REQUESTS_CHANNEL_ID`
   - `RELATIONSHIP_UPDATES_CHANNEL_ID`
   - `RELATIONSHIP_DASHBOARD_CHANNEL_ID`
   - `RELATIONSHIP_REQUIRED_ROLES_CREATE` (comma-separated role IDs; unset means no role gate)
   - `RELATIONSHIP_REQUIRED_ROLES_ACCEPT` (comma-separated role IDs; unset means no role gate)
   - `RELATIONSHIP_REQUIRED_ROLES_END` (comma-separated role IDs; unset means no role gate)
   - `BOT_RUNTIME_OVERRIDES_FILE` (default: `runtime_overrides.local.json`)
5. Start the bot:
   - `python -m bot.main`

## Testing & CI

- **Coverage gate:** CI enforces a minimum test coverage of 80% (see `pyproject.toml`).
- **Run tests locally:**
   - `pip install -e .[dev]`
   - `python -m pytest`
- **Coverage options:** The project config uses `--cov=bot --cov-report=term-missing --cov-fail-under=80` via `pyproject.toml`'s pytest settings.
- **Contributing:** When adding features or behavior, include tests covering new code paths and run the coverage check locally before opening PRs.
- **Current test-suite status (2026-04-03):** `python -m pytest -q` currently reports failures in `tests/bot/test_main.py`, one restart-cog assertion, and one request-channel relationship-cog test; fix these before relying on full-suite green checks.

## Slash command registration

- Commands are always synced to the guild identified by `COMMAND_GUILD_ID`.
- Global command sync is intentionally disabled for the current private-bot deployment model.

## Runtime overrides

`/admin_setup` allows authorized admins to set or clear runtime override values.

- Overrides are stored in JSON (`runtime_overrides.local.json` by default).
- Overrides are validated and then applied on top of process environment values.
- Use an empty modal value to remove an override key.

## Relationship legacy import

Import active owner/pet links from legacy SQLite schema:

```bash
python -m bot.tools.import_legacy_relationships /path/to/legacy.sqlite3 --target-db /path/to/relationships.sqlite3
```

Importer behavior summary:

- Imports only active legacy relationships (`end_time IS NULL` and status not in `ended/deleted/rejected`).
- Writes accepted paired edges (`owns_pet` and `owned_by`) in the new relationship graph.
- Skips inactive rows and duplicates already present.

Schema compatibility note:

- `RelationshipService` performs startup backfills for legacy SQLite files (for example, adding newer columns like `expires_at` when missing).

## Adding new relationship types (developer workflow)

Relationship types are now intended to be added in code (not via a dedicated admin slash command). The primary extension point is `bot/services/relationship_service.py`:

- Add entries to `DEFAULT_RELATIONSHIP_TYPES` for built-in types.
- Or use `build_relationship_type_pair(...)` to generate consistent forward/reverse definitions and merge them into `DEFAULT_RELATIONSHIP_TYPES`.

This keeps relationship behavior explicit in version-controlled code and makes review/testing straightforward.

Built-in note: `trial` is included as a temporary relationship type with a default 7-day expiration window. Developers can override this per request by passing `metadata={"expires_in_days": <days>}` when calling `create_request(...)`.

## Deployment notes (`/restart` + systemd)

Recommended systemd unit essentials:

```ini
[Service]
WorkingDirectory=/home/ubuntu/adoption_bot
ExecStart=/home/ubuntu/adoption_bot/venv/bin/python -m bot.main
EnvironmentFile=/home/ubuntu/adoption_bot/.env
Restart=on-failure
RestartSec=2
```

After unit changes:

```bash
sudo systemctl daemon-reload
sudo systemctl restart adoption-bot
sudo systemctl status adoption-bot
```

## Additional docs

- `docs/operations.md` — deployment and incident runbook.
- `docs/security.md` — threat model and admin permission policy.
- `docs/phase3_relationship_request_channel_plan.md` — relationship request channel flow details.
- `DEVELOPMENT_PLAN.md` — phased roadmap and current status snapshot.
