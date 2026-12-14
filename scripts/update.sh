#!/bin/bash
#
# RVA Figure Drawing Calendar - Update Script
# Runs the calendar pipeline (scrape, validate, publish), then commits and pushes
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
DATA_DIR="$PROJECT_DIR/site/data"
DATA_FILE="$DATA_DIR/events.json"
DATA_FILES=(
    "$DATA_FILE"
    "$DATA_DIR/venues.json"
    "$DATA_DIR/calendar.ics"
    "$DATA_DIR/feed.xml"
    "$DATA_DIR/health.json"
)
LOG_FILE="$PROJECT_DIR/logs/scrape.log"
LOCK_FILE="$PROJECT_DIR/.cache/update.lock"

# Acquire a kernel-enforced, crash-released exclusive lock before entering the body.
if [ "${RVA_FD_UPDATE_LOCK_PATH:-}" != "$LOCK_FILE" ]; then
    exec python3 -c '
import fcntl, os, sys
lock_path = sys.argv[1]
os.makedirs(os.path.dirname(lock_path), exist_ok=True)
fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
try:
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.stderr.write(f"Another update is already running (lock {lock_path})\n")
    sys.exit(1)
os.set_inheritable(fd, True)
os.environ["RVA_FD_UPDATE_LOCK_PATH"] = lock_path
os.execvp(sys.argv[2], sys.argv[2:])
' "$LOCK_FILE" "$0" "$@"
fi

# Load notification helper
source "$SCRIPT_DIR/notify.sh"

# Ensure directories exist
mkdir -p "$DATA_DIR" "$(dirname "$LOG_FILE")"

cd "$PROJECT_DIR"

echo "$(date '+%Y-%m-%d %H:%M:%S') - Starting scrape" >> "$LOG_FILE"

# Scrape (cached per source), validate and write every data file.
# A failed validation leaves the previous files untouched.
echo "Running pipeline..."
if ! python3 "$SCRIPT_DIR/run_pipeline.py" 2>> "$LOG_FILE"; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') - Pipeline failed, keeping previous data" >> "$LOG_FILE"
    notify_error "RVA Drawing Calendar" "Pipeline failed. Keeping previous data." "$LOG_FILE"
    exit 1
fi

EVENT_COUNT=$(python3 -c 'import json, sys; print(len(json.load(open(sys.argv[1]))["events"]))' "$DATA_FILE")
echo "$(date '+%Y-%m-%d %H:%M:%S') - Published $EVENT_COUNT events" >> "$LOG_FILE"

# Git commit and push (if in a git repo)
if [ -d .git ]; then
    PRESENT=()
    for file in "${DATA_FILES[@]}"; do
        if [ -f "$file" ]; then
            PRESENT+=("$file")
        fi
    done

    # `git status` (unlike `git diff`) also reports a new, still untracked file
    if [ -n "$(git status --porcelain -- "${PRESENT[@]}")" ]; then
        echo "Committing changes..."
        git add "${PRESENT[@]}"
        git commit -m "Update events $(date '+%Y-%m-%d')"

        if git remote -v | grep -q origin; then
            echo "Pushing to remote..."
            git push origin main || git push origin master || true
        fi

        echo "$(date '+%Y-%m-%d %H:%M:%S') - Committed and pushed" >> "$LOG_FILE"
    else
        echo "No changes to commit"
        echo "$(date '+%Y-%m-%d %H:%M:%S') - No changes" >> "$LOG_FILE"
    fi
fi

notify "RVA Drawing Calendar" "Updated $EVENT_COUNT events successfully."
echo "Done!"
