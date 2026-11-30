#!/usr/bin/env bash
# PLAY POINT — keep-alive (Linux/VM).
# Restarts main.py if it stopped. Run every 10 minutes via cron:
#   */10 * * * * /path/to/play-point/scripts/keep_alive.sh
set -u
cd "$(dirname "$0")/.."
# NOTE: use the anchored pattern — plain "python main.py" also matches
# the shell running this script (its cmdline contains the literal string),
# which fooled the check on 2026-11-30 and left the bot down.
if ! pgrep -f "^\.venv/bin/python main\.py$" >/dev/null 2>&1; then
  echo "$(date -Is) play-point down, restarting" >> logs/keep_alive.log
  nohup .venv/bin/python main.py >> logs/play_point.log 2>&1 &
fi
