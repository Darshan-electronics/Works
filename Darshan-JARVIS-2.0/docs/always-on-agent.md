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

## Unified agent workflow

The Agent Workspace tab and persistent chat bar combine these steps:

1. Inspect the active desktop app (best-effort X11 window title/process; Wayland may not expose the focused window).
2. Inspect a project folder inside the configured JARVIS workspace. The scanner excludes hidden folders, dependency trees, build outputs, model/data directories and likely secret files, and only returns a bounded file tree plus selected text snippets.
3. Search saved knowledge and, when enabled, the configured SearXNG services for documentation.
4. Generate code proposals using the project's README/manifests/relevant source snippets and saved notes. Proposals remain pending until approved in Self-Modification.
5. Run selected project tests only after a confirmation prompt. Supported commands are pytest, npm test, npm run test and node --test. When they fail, JARVIS returns a diagnosis based on the captured output and project context.
6. Save technical notes in the local SQLite/FTS knowledge base and search them later.

Project paths are relative to the configured JARVIS workspace (default: `Darshan-JARVIS-2.0/workspace`). Put projects you want JARVIS to inspect inside that directory, for example `workspace/jarvis_projects/MyProject`.

## Unified agent commands

- `inspect current app` — identify and explain the active app if desktop metadata allows it, research documentation and save a sourced note.
- `inspect app KiCad` — research a named application even when Wayland does not reveal the active window.
- `ask project jarvis_projects/MyProject: explain the firmware architecture` — inspect the selected project and answer using its files and documentation.
- `write code in jarvis_projects/MyProject to src/main.py: add a typed UART driver with tests` — generate a proposal at the selected project path.
- `test project jarvis_projects/MyProject with python -m pytest` — run tests after confirmation and diagnose failures.
- `save knowledge STM32 CAN timing: CAN1 runs at 500 kbps with ...` — add a searchable engineering note.
- `find knowledge: STM32 CAN timing` — search saved notes.

## Scope and limitations

- JARVIS reads desktop application/process metadata and a bounded set of project text files. It does not continuously record the screen, read arbitrary window contents, inspect browser tabs, or access arbitrary paths outside the JARVIS workspace.
- Current-app detection is best-effort on X11 with xdotool. Standard Wayland sessions may not disclose the focused window; in that case name the application explicitly.
- Test commands execute project test code after confirmation. Keep third-party tests and dependencies trusted.
- Code generation creates review proposals only. It does not claim tests passed until a confirmed test run returns a passing result.
- Documentation research depends on the configured SearXNG search endpoint(s). Search results are references, not proof that every result is official or current.

 
## Engineering Project Factory

The Project Factory turns a plain-language engineering request into a saved project lifecycle:

1. **Plan** — creates a structured plan with objective, requirements, architecture, interfaces, components, risks, acceptance criteria and a bounded file plan. Optional documentation search runs through the configured SearXNG endpoint(s).
2. **Generate** — creates up to five file proposals per batch. Every file is a separate Self-Modification proposal. No source file is changed until it is individually approved.
3. **Build** — executes one allow-listed build command inside the project folder after confirmation: make, ninja, cmake --build, npm run build, cargo build, idf.py build, PlatformIO, west or gradle. Build logs are saved to project memory. It does not automatically install dependencies.
4. **Validate** — records the exact SHA-256 hashes of validated source files. Current profiles:
   - Python compile
   - JavaScript syntax and TypeScript compiler check
   - C/C++ syntax-only compile
   - Icarus Verilog/SystemVerilog compile
   - Icarus Verilog simulation (compile plus vvp run; use the testbench module as top)
   - Verilator lint
   - Yosys hierarchy/proc/check flow
   - ngspice batch simulation
   - KiCad PCB DRC and schematic ERC
5. **Test** — runs pytest, npm test, npm run test or node --test after confirmation and stores the result/diagnosis in project memory.
6. **Remember** — each engineering project has its own SQLite-backed note namespace for interface decisions, pin mappings, build/test/validation runs, failures and design assumptions.
7. **Publish** — creates a Git branch and pull request. It will only include planned text files that have an APPLIED proposal and a successful validation hash matching the current file bytes. It never merges the PR.

### Use the Project Factory UI

Open **PROJECT FACTORY** in the JARVIS dashboard. Enter a project request, create the plan, then use its project ID to generate proposals, approve them in **SELF-MODIFICATION**, run the correct validation profile(s), and publish.

### Typed commands

- build project: create an STM32F103 CAN ECU with ADC temperature and potentiometer inputs
- generate project followed by a 32-character project ID
- run project tests followed by a 32-character project ID and a colon, then python -m pytest -q

The UI exposes build, validation/simulation, project tests, project notes and GitHub publishing controls.

### GitHub configuration

To enable pull-request publishing on the Rocky Linux machine, set a GitHub token in the local .env file. Use a fine-grained token restricted to the target repository with **Contents: Read and write** and **Pull requests: Read and write** permissions. Never commit the token, print it in logs, or paste it into project memory. The publisher always creates a branch and PR; it does not push directly to the default branch or merge.

### Scope and validation notes

- Project files are generated under workspace/engineering_projects/<project-slug-and-id>/.
- The project scanner excludes hidden directories, dependency trees, build outputs, model/data folders and likely secrets.
- HDL simulation runs the generated testbench executable in a temporary directory; it does not program an FPGA or connect physical hardware.
- Yosys checks are a synthesis front-end flow, not timing closure or physical design.
- ngspice and KiCad checks require those tools to be installed locally. A missing tool is reported as a failed check, not silently skipped.
- GitHub publishing supports bounded UTF-8 text files only. Binary deliverables, secrets, and unapproved files are excluded.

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
