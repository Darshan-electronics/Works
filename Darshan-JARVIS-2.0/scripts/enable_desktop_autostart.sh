#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p "$ROOT/logs"

if [[ $EUID -eq 0 ]]; then
  echo "Run this script as your signed-in desktop user, without sudo. It requests sudo only for Electron sandbox setup." >&2
  exit 1
fi

if [[ ! -x "$ROOT/.venv/bin/uvicorn" ]]; then
  echo "JARVIS backend environment is missing. Run scripts/install_rocky.sh first." >&2
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "npm is missing. Install Node.js/npm before enabling the desktop app." >&2
  exit 1
fi

if ! command -v systemctl >/dev/null 2>&1 || ! systemctl --user cat jarvis.service >/dev/null 2>&1; then
  echo "The JARVIS user service is not installed. Run scripts/install_rocky.sh first." >&2
  exit 1
fi
systemctl --user enable --now jarvis.service

if [[ $EUID -eq 0 ]]; then
  SUDO=""
elif command -v sudo >/dev/null 2>&1; then
  SUDO="sudo"
else
  echo "sudo is required once to configure Electron's Linux sandbox helper." >&2
  exit 1
fi

run_privileged() {
  if [[ -n "$SUDO" ]]; then
    $SUDO "$@"
  else
    "$@"
  fi
}

echo "Installing/updating the JARVIS desktop shell..."
(cd "$ROOT/desktop" && npm install)

# Electron's setuid sandbox helper must be configured once at installation.
# The desktop launcher itself never invokes sudo during login.
SANDBOX_HELPER="$ROOT/desktop/node_modules/electron/dist/chrome-sandbox"
if [[ -f "$SANDBOX_HELPER" ]]; then
  run_privileged chown root:root "$SANDBOX_HELPER"
  run_privileged chmod 4755 "$SANDBOX_HELPER"
  echo "Electron sandbox helper configured."
else
  echo "NOTE: chrome-sandbox helper not present; Electron will use the host's available Chromium sandbox."
fi

APP_DIR="$HOME/.local/share/applications"
AUTOSTART_DIR="$HOME/.config/autostart"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$APP_DIR" "$AUTOSTART_DIR" "$BIN_DIR"

AUTOSTART_LAUNCHER="$BIN_DIR/darshan-jarvis-autostart"
cat > "$AUTOSTART_LAUNCHER" <<EOF
#!/usr/bin/env bash
exec bash "$ROOT/scripts/start_desktop.sh"
EOF
chmod 755 "$AUTOSTART_LAUNCHER"

cat > "$APP_DIR/darshan-jarvis.desktop" <<EOF
[Desktop Entry]
Name=DARSHAN JARVIS 2.0
Comment=Personal engineering and business assistant
Exec="$AUTOSTART_LAUNCHER"
Terminal=false
Type=Application
Categories=Development;Engineering;Utility;
StartupNotify=true
EOF

cat > "$AUTOSTART_DIR/darshan-jarvis.desktop" <<EOF
[Desktop Entry]
Name=DARSHAN JARVIS 2.0
Comment=Start JARVIS when you sign in to GNOME
Exec="$AUTOSTART_LAUNCHER"
Terminal=false
Type=Application
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=8
StartupNotify=true
EOF

echo "Application launcher: $APP_DIR/darshan-jarvis.desktop"
echo "GNOME autostart:      $AUTOSTART_DIR/darshan-jarvis.desktop"
echo "JARVIS will open after you sign in to your desktop session."

# When run from an active GNOME session, open JARVIS immediately as well.
# The same desktop file starts it automatically on the next sign-in.
if [[ -n "${DISPLAY:-}" || -n "${WAYLAND_DISPLAY:-}" ]]; then
  echo "Launching JARVIS in the current graphical session..."
  nohup "$AUTOSTART_LAUNCHER" >/dev/null 2>&1 &
fi
