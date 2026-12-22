#!/bin/bash
set -euo pipefail
LABEL="dev.claim-harness.local"
DOMAIN="gui/$(id -u)"
if /bin/launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
  /bin/launchctl bootout "$DOMAIN/$LABEL"
  echo "Harness stopped. Saved conversations and files are preserved."
else
  echo "Harness is not running through the launcher."
fi
