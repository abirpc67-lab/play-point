#!/usr/bin/env bash
# PLAY POINT — keep-alive (Linux/VM).
# Restarts main.py if it stopped. Run every 10 minutes via cron:
#   */10 * * * * /path/to/play-point/scripts/keep_alive.sh
set -u
cd "$(dirname "$0")/.."
if ! pgrep -f "python main.py" >/dev/null 2>&1; then
  echo "$(date -Is) play-point down, restarting" >> logs/keep_alive.log
  nohup .venv/bin/python main.py >> logs/play_point.log 2>&1 &
fi
