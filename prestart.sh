#!/bin/bash

LOG_FILE="/home/ubuntu/adoption_bot/git_pull.log"
VENV_PATH="/home/ubuntu/adoption_bot/.venv/bin/activate"

cd /home/ubuntu/adoption_bot || exit 0

echo "==== $(date) ====" >> "$LOG_FILE"

if [ -f "$VENV_PATH" ]; then
    # shellcheck disable=SC1090
    source "$VENV_PATH"
    echo "Activated virtual environment: $VENV_PATH" >> "$LOG_FILE"
else
    echo "Virtual environment not found at $VENV_PATH; continuing without activation." >> "$LOG_FILE"
fi

/usr/bin/git pull >> "$LOG_FILE" 2>&1
STATUS=$?

if [ $STATUS -ne 0 ]; then
    echo "Git pull failed with exit code $STATUS" >> "$LOG_FILE"

    # OPTIONAL: send Discord webhook message
    if [ -n "$DISCORD_WEBHOOK_URL" ]; then
        curl -H "Content-Type: application/json" \
             -d '{"content":"⚠️ Git pull failed on bot startup"}' \
             "$DISCORD_WEBHOOK_URL" >> "$LOG_FILE" 2>&1
    fi
else
    echo "Git pull succeeded" >> "$LOG_FILE"
fi

exit 0  # Always succeed so systemd continues
