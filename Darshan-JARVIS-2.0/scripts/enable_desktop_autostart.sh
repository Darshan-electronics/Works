#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN_DIR="$HOME/.local/bin"
AUTOSTART_DIR="$HOME/.config/autostart"
LAUNCHER="$BIN_DIR/darshan-jarvis-start"
DESKTOP_FILE="$AUTOSTART_DIR/darshan-jarvis.desktop"

mkdir -p "$BIN_DIR" "$AUTOSTART_DIR"

cat > "$LAUNCHER" <<EOF
#!/usr/bin/env bash
exec "$ROOT/scripts/start_desktop.sh"
EOF
chmod 700 "$LAUNCHER"

# The launcher path is kept in a simple home-relative install location.
# Standard Linux home paths do not contain spaces; fail clearly if this one does.
case "$LAUNCHER" in
  *" "*)
    echo "Your home path contains spaces. Start JARVIS manually with:"
    echo "  $ROOT/scripts/start_desktop.sh"
    exit 1
    ;;
esac

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Darshan JARVIS 2.0
Comment=Start the always-on JARVIS desktop assistant
Exec=$LAUNCHER
Terminal=false
X-GNOME-Autostart-enabled=true
NoDisplay=false
EOF

chmod 600 "$DESKTOP_FILE"
echo "JARVIS desktop autostart enabled."
echo "It will open after you sign in to your graphical desktop."
echo "To disable it, remove: $DESKTOP_FILE"
