#!/bin/bash
# Install (or reinstall) the weekday 8:45 a.m. launchd job that runs scripts/run_local.sh on this Mac.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="com.tripwires.daily"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs/tripwires" "$HOME/.config/tripwires"
sed -e "s|__REPO__|$REPO|g" -e "s|__HOME__|$HOME|g" "$REPO/scripts/$LABEL.plist.template" > "$PLIST"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
launchctl enable "gui/$(id -u)/$LABEL"
echo "installed $PLIST"
launchctl print "gui/$(id -u)/$LABEL" | grep -E "state|last exit|program" | head -5 || true
echo "Next: put your keys in $HOME/.config/tripwires/env (see scripts/env.example), then test with: bash $REPO/scripts/run_local.sh"
