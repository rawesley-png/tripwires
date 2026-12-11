#!/bin/bash
# Run the tripwires engine on this Mac and publish the result to GitHub Pages.
# The Claude checks go through the Claude Code command line (your subscription), not API credits.
# Installed by scripts/install_launchd.sh to run weekdays at 8:45 a.m.; run it by hand any time.
set -u
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$HOME/Library/Logs/tripwires"; mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/run.log"
ENV_FILE="${TRIPWIRES_ENV:-$HOME/.config/tripwires/env}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.claude/local:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG"; }

log "---- tripwires local run start ----"
if [ -f "$ENV_FILE" ]; then set -a; . "$ENV_FILE"; set +a; elif [ ! -f "$REPO/.env" ]; then log "no keys found: create $REPO/.env (the engine reads it) or $ENV_FILE — see scripts/env.example"; fi
export SOFT_BACKEND=claude-cli
export CLAUDE_CLI_MODEL="${CLAUDE_CLI_MODEL:-sonnet}"   # same tier the API path used; override in the env file
unset ANTHROPIC_API_KEY            # never bill the API from this machine
command -v claude >/dev/null 2>&1 || log "WARNING: claude CLI not on PATH; Claude checks will be skipped (set CLAUDE_CLI in $ENV_FILE)"

cd "$REPO" || { log "repo not found at $REPO"; exit 1; }
git pull --rebase --autostash -q origin main 2>>"$LOG" || log "git pull failed (continuing with local copy)"

if [ "$(date +%u)" = "1" ]; then ARGS="--digest"; else ARGS=""; fi
if python3 tripwires.py $ARGS >>"$LOG" 2>&1; then log "engine finished"; else log "engine exited non-zero (see log above)"; fi

git add docs history.json state.json changelog.json constituents.json 2>>"$LOG"
if git -c user.name=tripwires -c user.email=tripwires@users.noreply.github.com commit -q -m "tripwires $(date +%F) (local)" 2>>"$LOG"; then
  if git push -q origin main 2>>"$LOG"; then log "published"; else log "git push failed — will retry next run"; fi
else
  log "nothing to publish"
fi
# keep the log under ~2 MB
if [ "$(wc -c <"$LOG")" -gt 2000000 ]; then tail -c 1000000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"; fi
log "---- end ----"
