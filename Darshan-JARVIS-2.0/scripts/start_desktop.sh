#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p "$ROOT/logs"
exec >>"$ROOT/logs/jarvis-desktop.log" 2>&1

echo "[$(date --iso-8601=seconds)] Starting DARSHAN JARVIS desktop..."

if [[ ! -x "$ROOT/.venv/bin/uvicorn" ]]; then
  echo "ERROR: JARVIS Python environment is missing. Run scripts/install_rocky.sh."
  command -v notify-send >/dev/null 2>&1 && notify-send "DARSHAN JARVIS" "Setup is incomplete. Run scripts/install_rocky.sh."
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "ERROR: npm is missing. Re-run the Rocky Linux installer."
  command -v notify-send >/dev/null 2>&1 && notify-send "DARSHAN JARVIS" "npm is missing. Re-run the installer."
  exit 1
fi

if [[ ! -d "$ROOT/desktop/node_modules/electron" ]]; then
  echo "ERROR: Electron is not installed. Run scripts/install_rocky.sh."
  command -v notify-send >/dev/null 2>&1 && notify-send "DARSHAN JARVIS" "Desktop components are missing. Re-run the installer."
  exit 1
fi

# The user service owns the backend lifecycle. Never launch a second Uvicorn
# process here; that could conflict with systemd's restart policy.
if command -v systemctl >/dev/null 2>&1 && systemctl --user cat jarvis.service >/dev/null 2>&1; then
  systemctl --user start jarvis.service || true
fi

echo "Waiting for the JARVIS backend..."
ready=false
for attempt in $(seq 1 60); do
  if curl -fsS --max-time 2 http://127.0.0.1:8787/health >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 1
done

if [[ "$ready" != true ]]; then
  echo "ERROR: JARVIS backend did not become ready. Check: systemctl --user status jarvis"
  command -v notify-send >/dev/null 2>&1 && notify-send "DARSHAN JARVIS startup issue" "The backend did not become ready. Check the JARVIS user service."
  exit 1
fi

echo "Backend is ready; launching desktop application."
exec npm --prefix "$ROOT/desktop" start
