# adoption_bot

Modular Discord bot foundation using **latest discord.py** conventions.

## Run locally

1. Create and activate a virtual environment.
2. Install dependencies:
   - `pip install -e .[dev]`
3. Set required env vars:
   - `DISCORD_BOT_TOKEN`
   - `RESTART_ADMIN_USER_IDS`
   - `RESTART_ADMIN_ROLE_IDS`
   - Optional: `COMMAND_GUILD_ID` (for instant per-guild slash command registration in development)
4. Start bot:
   - `python -m bot.main`

## Current implemented slice

- `/ping` slash command
- `/restart` command boundary + restart authorization service with graceful shutdown trigger
- Online status post on startup (when `STATUS_CHANNEL_ID` is configured)
- Typed config loader, permission helpers, shutdown utility, and unit tests for restart flow/auth logic

### Slash command registration mode

- If `COMMAND_GUILD_ID` is set, the bot syncs slash commands directly to that guild for faster updates.
- If `COMMAND_GUILD_ID` is unset, the bot falls back to global slash command sync.

Example for your server:

```bash
export COMMAND_GUILD_ID=1435764651072688293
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

## Logging behavior

- The bot logs to both stdout/stderr (journalctl) and a local file at `<repo>/logs/adoption_bot.log` by default (resolved from code location, not current working directory).
- You can override the file location with `LOG_FILE=/some/path/bot.log`. If the file path cannot be created/opened, the bot warns and continues with stream logging only.
- Startup config logging includes:
  - where config is being loaded from (`os.environ`, current working directory, environment-file hint)
  - whether required vars are present (without printing secret token values)
  - raw values for non-secret config entries to make debugging easier
