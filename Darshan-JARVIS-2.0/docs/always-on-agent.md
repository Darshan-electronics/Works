# Always-on JARVIS agent upgrade

This branch adds a persistent desktop companion and a first safe layer of local computer tooling.

## Features

- The chat input is pinned to the bottom of the dashboard and submits with Enter. No mode/model picker is required.
- The Electron desktop window is configured to stay above other windows.
- JARVIS addresses the user as **Sir** in chat replies.
- The desktop inventory reads visible Linux application launchers and process names. Chat receives this inventory as context; simple app-purpose questions also attempt a SearXNG web lookup.
- The terminal runner executes an allow-listed set of inspection, Git, test, syntax-check and build commands without a shell, from the JARVIS project directory. Each execution requires confirmation.
- App launch requests are resolved only against known .desktop launchers and require confirmation. On X11, JARVIS can also read the active window title and owning process when xdotool is installed. Wayland restrictions are reported instead of pretending to see the screen.
- The Flatpak manager can install or remove a named user-level Flathub app after confirmation.
- Rocky Linux DNF package search is available, and install/remove actions use the desktop PolicyKit authentication prompt.
- HTTPS downloads are saved to ~/Downloads/JARVIS, limited to 1 GiB, checked against private/local destinations, hashed with SHA-256 and never executed automatically.
- A typed code-generation request can create a complete file draft in the isolated workspace. It enters the existing review queue and is not applied before approval.
- Background learning waits until there has been no JARVIS chat activity for 30 minutes, searches a small interest list, then stores a source-backed note. It runs at most once per configured interval (six hours by default).
- Code edits can be submitted as proposals and reviewed in the Self-Modification section before they are applied.

## Update on Rocky Linux

Run these commands from the repository root (the folder containing Darshan-JARVIS-2.0):

```bash
cd ~/Works
git fetch origin
git checkout feat/jarvis-always-on-desktop-agent
git pull --ff-only origin feat/jarvis-always-on-desktop-agent

cd Darshan-JARVIS-2.0
source .venv/bin/activate
python -m pip install -r requirements.txt
systemctl --user restart jarvis.service
```

To open the always-on-top desktop window:

```bash
cd ~/Works/Darshan-JARVIS-2.0
bash scripts/start_desktop.sh
```

To make the companion launch automatically after you sign in to GNOME:

```bash
bash scripts/enable_desktop_autostart.sh
```

This creates a user-level XDG autostart entry. Remove `~/.config/autostart/darshan-jarvis.desktop` to disable it.

The regular browser dashboard also has the fixed chat bar at http://127.0.0.1:8787.

## Commands you can type in the persistent chat bar

- `open app Firefox` — find the installed desktop launcher and ask before opening it.
- `explain app Firefox` or `what is this app?` — ask JARVIS to explain app/process context; active-window data is available on supported X11 sessions.
- `search packages yosys` — search the configured DNF repositories.
- `install app dnf yosys` / `remove app dnf yosys` — request a DNF action with confirmation and PolicyKit authentication.
- `install flatpak org.mozilla.firefox` / `remove flatpak org.mozilla.firefox` — manage a user Flatpak after confirmation.
- `download https://example.org/file.zip` — save a confirmed HTTPS download without executing it.
- `research: quantum FPGA control electronics` — search and save a sourced knowledge note.
- `write code src/example.py: build a typed CSV parser with validation` — generate a draft and send it to Self-Modification for review.
- `terminal: python -m pytest` — run an allow-listed test/build command after confirmation.

The app-aware chat context is metadata-based. It cannot read every window's contents or inspect browser tabs. Downloads support HTTPS URLs only, block local/private destinations and are not run automatically. Arbitrary installers, paid software entitlements and license restrictions are not bypassed.

## Configure research interests

Optional settings can be added to the project's .env file:

```dotenv
JARVIS_BACKGROUND_LEARNING=true
JARVIS_LEARNING_IDLE_MINUTES=30
JARVIS_LEARNING_INTERVAL_HOURS=6
JARVIS_INTERESTS=VLSI and semiconductor design;quantum computing hardware;AI accelerators and electronics;embedded systems and robotics
```

Background research requires the configured SearXNG service to be reachable. JARVIS stores source-backed notes for retrieval; it does not retrain its model weights.

## Safety and current limits

- The desktop inventory is metadata/process based, not continuous screen recording. Exact foreground-window detection can be restricted by Wayland.
- Terminal execution is not an unrestricted root shell. Shell chaining, redirection, privilege escalation and destructive commands are blocked. Commands must run inside the JARVIS project directory and are confirmed individually.
- App install/removal is limited to user-level Flatpak packages from the configured Flathub remote. It does not bypass paid licenses, DRM, account restrictions or software terms.
- This is a foundational agent upgrade, not yet a fully autonomous system that can safely control every application or download every file without review.
