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
4. Start bot:
   - `python -m bot.main`

## Current implemented slice

- `/ping` slash command
- `/restart` command boundary + restart authorization service with graceful shutdown trigger
- Online status post on startup (when `STATUS_CHANNEL_ID` is configured)
- Typed config loader, permission helpers, shutdown utility, and unit tests for restart flow/auth logic
