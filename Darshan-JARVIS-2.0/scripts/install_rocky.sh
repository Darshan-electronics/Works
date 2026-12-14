#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p "$ROOT/logs"

echo "=== DARSHAN JARVIS 2.0 — Rocky Linux installer ==="
if ! command -v dnf >/dev/null 2>&1; then
  echo "This installer requires a DNF-based system such as Rocky Linux 10." >&2
  exit 1
fi

if [[ ! -r /etc/os-release ]]; then
  echo "Cannot identify this Linux distribution." >&2
  exit 1
fi
. /etc/os-release
case "${ID:-}" in
  rocky|rhel|centos|almalinux|fedora) ;;
  *)
    echo "Detected ${PRETTY_NAME:-unknown}; this installer is intended for Rocky/RHEL/Fedora." >&2
    exit 1
    ;;
esac

if [[ $EUID -eq 0 ]]; then
  SUDO=""
elif command -v sudo >/dev/null 2>&1; then
  SUDO="sudo"
else
  echo "Install sudo or run this installer as root." >&2
  exit 1
fi

run_privileged() {
  if [[ -n "$SUDO" ]]; then
    $SUDO "$@"
  else
    "$@"
  fi
}

echo "[1/8] Installing base packages..."
run_privileged dnf install -y \
  python3 python3-pip python3-devel \
  git curl wget gcc gcc-c++ make pkgconf-pkg-config \
  openssl-devel libffi-devel libxml2-devel libxslt-devel zlib-devel \
  graphviz jq unzip xdg-utils libnotify sqlite iproute nodejs npm

# EDA utilities are optional on Rocky repositories. Do not fail the JARVIS
# backend setup if a package is unavailable in the configured repositories.
run_privileged dnf install -y epel-release || true
run_privileged dnf install -y verilator iverilog yosys kicad || true

echo "[2/8] Installing Ollama if needed..."
if ! command -v ollama >/dev/null 2>&1; then
  INSTALLER="$(mktemp)"
  trap 'rm -f "$INSTALLER"' EXIT
  curl -fsSL https://ollama.com/install.sh -o "$INSTALLER"
  run_privileged bash "$INSTALLER"
  rm -f "$INSTALLER"
  trap - EXIT
fi

echo "[3/8] Starting Ollama service..."
if command -v systemctl >/dev/null 2>&1; then
  run_privileged systemctl enable --now ollama || true
fi
if ! curl -fsS --max-time 3 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  nohup ollama serve >"$ROOT/logs/ollama.log" 2>&1 &
  sleep 4
fi
curl -fsS --max-time 5 http://127.0.0.1:11434/api/tags >/dev/null || {
  echo "Ollama did not become ready. Check logs/ollama.log and systemctl status ollama." >&2
  exit 1
}

echo "[4/8] Preparing Python environment..."
mkdir -p data workspace logs
touch workspace/.gitkeep
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip wheel
python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
chmod 600 .env

python - <<'PY'
from pathlib import Path
import secrets

path = Path(".env")
lines = path.read_text(encoding="utf-8").splitlines()
found = False
updated = []
for line in lines:
    if line.startswith("JARVIS_ACCESS_TOKEN="):
        found = True
        value = line.split("=", 1)[1].strip()
        if not value or value == "generate_a_long_random_token" or len(value) < 32:
            line = "JARVIS_ACCESS_TOKEN=" + secrets.token_hex(32)
    updated.append(line)
if not found:
    updated.append("JARVIS_ACCESS_TOKEN=" + secrets.token_hex(32))
path.write_text("\n".join(updated) + "\n", encoding="utf-8")
path.chmod(0o600)
print("JARVIS access token is configured (value not displayed).")
PY

echo "[5/8] Downloading the lightweight local model..."
ollama pull qwen3.5:2b
ollama pull embeddinggemma || echo "Embedding model unavailable; keyword memory remains available."

echo "[6/8] Running checks..."
python -m compileall -q app tests
python -m unittest discover -s tests -v
python - <<'PY'
from dotenv import dotenv_values
values = dotenv_values(".env")
assert values.get("JARVIS_ACCESS_TOKEN") and len(values["JARVIS_ACCESS_TOKEN"]) >= 32
assert values.get("AI_PROVIDER", "ollama").lower() == "ollama"
print("Local provider and token configuration: OK")
PY

echo "[7/8] Installing the user systemd service..."
mkdir -p "$HOME/.config/systemd/user"
sed "s#%h/Works/Darshan-JARVIS-2.0#$ROOT#g" \
  "$ROOT/systemd/jarvis.service" > "$HOME/.config/systemd/user/jarvis.service"
systemctl --user daemon-reload
systemctl --user enable --now jarvis.service

# Keep the user service active after logout/reboot. This does not expose it on
# the network; the unit binds Uvicorn to 127.0.0.1 only.
if command -v loginctl >/dev/null 2>&1; then
  run_privileged loginctl enable-linger "$USER" || true
fi

echo "[8/8] Preparing desktop launcher and GNOME autostart..."
if ! command -v npm >/dev/null 2>&1; then
  echo "npm was not installed. The backend is ready; install Node.js/npm for Electron." >&2
else
  (cd "$ROOT/desktop" && npm install)

  # Configure Electron's Linux setuid sandbox helper once during installation.
  # The desktop launcher never invokes sudo at login.
  SANDBOX_HELPER="$ROOT/desktop/node_modules/electron/dist/chrome-sandbox"
  if [[ -f "$SANDBOX_HELPER" ]]; then
    run_privileged chown root:root "$SANDBOX_HELPER"
    run_privileged chmod 4755 "$SANDBOX_HELPER"
    echo "Electron sandbox helper configured."
  else
    echo "NOTE: Electron chrome-sandbox helper was not present; Electron will use the host's available Chromium sandbox."
  fi

  APP_DIR="$HOME/.local/share/applications"
  AUTOSTART_DIR="$HOME/.config/autostart"
  BIN_DIR="$HOME/.local/bin"
  mkdir -p "$APP_DIR" "$AUTOSTART_DIR" "$BIN_DIR"

  # Use a wrapper so the actual repository path is safely shell-quoted,
  # including installations from directories containing spaces.
  AUTOSTART_LAUNCHER="$BIN_DIR/darshan-jarvis-autostart"
  cat > "$AUTOSTART_LAUNCHER" <<EOF
#!/usr/bin/env bash
exec "$ROOT/scripts/start_desktop.sh"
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

  echo "Desktop launcher installed: $APP_DIR/darshan-jarvis.desktop"
  echo "GNOME autostart enabled: $AUTOSTART_DIR/darshan-jarvis.desktop"
fi

echo
echo "=== JARVIS SETUP FINISHED ==="
echo "Backend service: systemctl --user status jarvis"
echo "Health endpoint: http://127.0.0.1:8787/health"
echo "Dashboard:       http://127.0.0.1:8787"
echo "Logs:            $ROOT/logs/jarvis.log"
echo "Ollama model:    qwen3.5:2b"
echo "The API is bound to localhost. Do not open port 8787 or 11434 to the Internet."
echo "The desktop window will open automatically after you sign in to GNOME."
