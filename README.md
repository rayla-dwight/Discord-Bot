# adoption_bot

Modular Discord bot foundation for an 18+ NSFW pet play server, implemented with **latest `discord.py` app-command patterns**.

## Features

- `/ping` for health checks.
- `/admin restart` restart orchestration with:
  - deny-by-default user/role allowlists,
  - explicit confirmation,
  - cooldown protection,
  - in-flight restart guard,
  - graceful shutdown path,
  - dedicated restart exit code (`85`) for supervisor relaunch.
- `/admin config view` and `/admin config set` for runtime configuration with categories, validation, and persistent local overrides.
- `/moderator help` and `/moderator relationship ...` for moderator-facing relationship review and workflow controls.
  - admins can also use the moderator command surface.
- Relationship system:
  - `/relationship` with `action` workflow (`create`, `accept`, `reject`, `cancel_request`, `end`, `view`),
  - `/family_tree` for Graphviz-rendered relationship tree images,
  - `/relationship_dashboard` for posting the public interaction dashboard,
  - `/moderator relationship ...` for relationship moderation workflows,
  - `/moderator relationship-type list` for moderator-visible type inspection,
  - optional request channel posts with interactive action components (`accept`, `reject`, `report`),
  - startup dashboard rehydration and periodic cleanup for expired temporary relationships,
  - relationship view output with single-row deduping, relationship IDs, and pending-state visibility.
- Shared ephemeral interaction cleanup that replaces the previous ephemeral response for a user and auto-dismisses managed ephemeral responses after a short delay.
- Status channel integration with persistent status-message update behavior.
- Structured logging and unit test coverage.

## Quick start

1. Create and activate a virtual environment.
2. Install dependencies:
   - `pip install -e .[dev]`
   - install Graphviz system binaries and ensure `dot` is on `PATH`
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

   Role-based env var notes:
   - `RESTART_ADMIN_ROLE_IDS`: comma-separated Discord role IDs allowed to use `/admin restart`.
   - `RELATIONSHIP_REQUIRED_ROLES_CREATE`: comma-separated Discord role IDs required for relationship creation when role gating is enabled.
   - `RELATIONSHIP_REQUIRED_ROLES_ACCEPT`: comma-separated Discord role IDs required for accepting relationship requests when role gating is enabled.
   - `RELATIONSHIP_REQUIRED_ROLES_END`: comma-separated Discord role IDs required for ending relationships when role gating is enabled.
   - There is currently no separate standalone `MODERATOR_ROLE_ID` environment variable in the runtime config.
5. Start the bot:
   - `python -m bot.main`

## Testing & CI

- **Coverage gate:** CI enforces a minimum test coverage of 80% (see `pyproject.toml`).
- **Run tests locally:**
   - `pip install -e .[dev]`
   - `python -m pytest`
- **Pytest cache behavior:** The repo disables pytest's cache provider by default to avoid Windows temp/cache permission issues in some environments.
- **Coverage options:** The project config uses `--cov=bot --cov-report=term-missing --cov-fail-under=80` via `pyproject.toml`'s pytest settings.
- **Contributing:** When adding features or behavior, include tests covering new code paths and run the coverage check locally before opening PRs.
- **Current test-suite status (2026-04-05):** focused regression suites covering `main`, admin flows, relationship flows, and the shared ephemeral response manager are green.

## Slash command registration

- Commands are always synced to the guild identified by `COMMAND_GUILD_ID`.
- Global command sync is intentionally disabled for the current private-bot deployment model.

## Runtime overrides

`/admin config ...` allows authorized admins to inspect, validate, set, or clear runtime override values.

- Overrides are stored in JSON (`runtime_overrides.local.json` by default).
- Overrides are validated and then applied on top of process environment values.
- Use `/admin config set key:<KEY>` without a value to clear an override.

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

## Adding new relationship types

Relationship types are currently exposed to moderators as read-only via `/moderator relationship-type list`. Type mutation remains developer-owned in code through `bot/services/relationship_service.py` defaults and related admin-internal helpers.

Built-in note: `trial` is included as a temporary relationship type with a default 7-day expiration window. Developers can override this per request by passing `metadata={"expires_in_days": <days>}` when calling `create_request(...)`.

## Family tree rendering dependency

`/family_tree` renders a PNG image using Graphviz.

- Python dependency: included via `graphviz` in `pyproject.toml`
- System dependency: Graphviz must be installed on the host and the `dot` executable must be available on `PATH`
- Runtime contract: the bot now treats Graphviz as required infrastructure and logs a startup warning if the runtime check fails

Ubuntu example:

```bash
sudo apt-get update
sudo apt-get install -y graphviz
dot -V
```

## Relationship storage and expiration policy

- The current roadmap intentionally keeps the paired forward/reverse row model in SQLite.
- Relationship read paths now collapse those paired rows into logical records for user/admin views where appropriate.
- Temporary relationship expiration is an expire-in-place policy, not a hard delete:
  - rows transition to lifecycle status `expired`,
  - audit/history fields are preserved,
  - active views can exclude expired rows while admin/debug/history paths can still inspect them later.

## Deployment notes (`/admin restart` + systemd)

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

## Running two bots on one VM (separate folders)

If you want this bot and a second bot on the same VM, keep each bot in its own directory, virtualenv, env file, and systemd unit.

Example layout:

```text
/home/ubuntu/bots/
  adoption_bot/
  other_bot/
```

High-level flow:

1. Clone each bot into its own folder.
2. Create a dedicated `.venv` per bot.
3. Keep each bot's tokens/config in that bot's own `.env` file (never share tokens across bots).
4. Run each bot under a different systemd service name.
5. If both bots use SQLite, keep each DB path distinct.

Example commands (adoption bot):

```bash
mkdir -p /home/ubuntu/bots
cd /home/ubuntu/bots
git clone <this-repo-url> adoption_bot

cd adoption_bot
python3 -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
```

Then create `/home/ubuntu/bots/adoption_bot/.env` with bot-specific secrets and IDs.

Example systemd unit for this bot:

```ini
[Unit]
Description=Discord Adoption Bot
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/bots/adoption_bot
EnvironmentFile=/home/ubuntu/bots/adoption_bot/.env
ExecStart=/home/ubuntu/bots/adoption_bot/.venv/bin/python -m bot.main
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
```

Create a second unit for your other bot with its own paths, environment file, and start command. Do not point both services to the same folder or token.

## Additional docs

- `docs/operations.md` - deployment and incident runbook.
- `docs/security.md` - threat model and admin permission policy.
- `DEVELOPMENT_PLAN.md` - roadmap, current status snapshot, and active execution plan.
