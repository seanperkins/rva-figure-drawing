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
LOCK_FILE="$PROJECT_DIR/.update.lock"

# Load notification helper
source "$SCRIPT_DIR/notify.sh"

LOCK_OWNED=0

# Cleanup function
cleanup() {
    if [ "$LOCK_OWNED" -eq 1 ]; then
        rm -f "$LOCK_FILE"
        # Scraper subprocesses leave the agent-browser daemon + headless Chromium running
        command -v agent-browser >/dev/null 2>&1 && agent-browser close >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT

# Check for lock file (prevent concurrent runs); auto-clear if stale (>6h)
STALE_LOCK_SECONDS=21600
if [ -f "$LOCK_FILE" ]; then
    LOCK_AGE=$(( $(date +%s) - $(stat -f %m "$LOCK_FILE" 2>/dev/null || echo 0) ))
    if [ "$LOCK_AGE" -gt "$STALE_LOCK_SECONDS" ]; then
        echo "Stale lock found (${LOCK_AGE}s old), removing"
        echo "$(date '+%Y-%m-%d %H:%M:%S') - Cleared stale lock (${LOCK_AGE}s)" >> "$LOG_FILE"
        rm -f "$LOCK_FILE"
    else
        echo "Another update is already running (lock ${LOCK_AGE}s old)"
        exit 1
    fi
fi
touch "$LOCK_FILE"
LOCK_OWNED=1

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
