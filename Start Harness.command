#!/bin/bash
# Double-click in Finder, or run: ./Start\ Harness.command
set -euo pipefail
umask 077
cd "$(dirname "$0")"
ROOT="$PWD"
PYTHON="$ROOT/.venv/bin/python"
URL="http://127.0.0.1:8787"
LABEL="dev.claim-harness.local"
DOMAIN="gui/$(id -u)"

if [[ ! -x "$PYTHON" || ! -f "$ROOT/frontend/dist/index.html" ]]; then
  echo "Initial setup is missing. Run ./run.sh once to install dependencies and build the UI."
  exit 1
fi

running() {
  /usr/bin/curl --fail --silent --max-time 2 "$URL/openapi.json" |
    "$PYTHON" -c 'import json,sys; sys.exit(json.load(sys.stdin).get("info",{}).get("title") != "ClaimHarness POC")' 2>/dev/null
}

if ! running; then
  if /usr/sbin/lsof -nP -iTCP:8787 -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port 8787 belongs to another application. Stop that application before starting Harness."
    exit 1
  fi
  mkdir -p "$ROOT/.data/logs"
  "$PYTHON" - "$ROOT" "$LABEL" <<'PY'
import os, pathlib, plistlib, sys
root = pathlib.Path(sys.argv[1])
config = {
    'Label': sys.argv[2],
    'ProgramArguments': [str(root/'.venv/bin/python'), '-m', 'uvicorn', 'server:app',
                         '--host', '127.0.0.1', '--port', '8787'],
    'WorkingDirectory': str(root),
    'RunAtLoad': True,
    'KeepAlive': True,
    'ThrottleInterval': 5,
    'StandardOutPath': str(root/'.data/logs/server.log'),
    'StandardErrorPath': str(root/'.data/logs/server-error.log'),
    'EnvironmentVariables': {'PATH': str(root/'.venv/bin') + ':/opt/homebrew/bin:/usr/local/bin:' + os.environ.get('PATH', '/usr/bin:/bin')},
}
if os.environ.get('AWS_PROFILE'):
    config['EnvironmentVariables']['AWS_PROFILE'] = os.environ['AWS_PROFILE']
with (root/'.data/harness-launchd.plist').open('wb') as handle:
    plistlib.dump(config, handle)
PY
  if /bin/launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
    /bin/launchctl kickstart "$DOMAIN/$LABEL"
  else
    /bin/launchctl bootstrap "$DOMAIN" "$ROOT/.data/harness-launchd.plist"
  fi
  for ((attempt=0; attempt<30; attempt++)); do
    if running; then break; fi
    sleep 1
  done
  if ! running; then
    echo "Harness did not start. Check: $ROOT/.data/logs/server-error.log"
    exit 1
  fi
fi

echo "Harness is running at $URL"
echo "Logs: $ROOT/.data/logs/"
echo "You can close this Terminal window; macOS keeps Harness running."
if [[ "${1:-}" != "--no-open" ]]; then /usr/bin/open "$URL"; fi
