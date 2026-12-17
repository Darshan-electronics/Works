# JARVIS Engineering Workbench

The Engineering Workbench is the engineering surface inside the existing Mission Control shell. It keeps the JARVIS voice, vision, research and Permission Guardian functions while bringing common engineering tools into one page.

## Workspace root

By default, the explorer uses the project's local `workspace/` directory. To browse an existing engineering repository instead, set `JARVIS_WORKSPACE` in the local ignored `.env` file to a trusted directory, for example:

```dotenv
JARVIS_WORKSPACE=/home/your-user/Works
```

Use the actual Linux username and only point this at a directory you intend JARVIS to inspect. Restart the backend after changing the setting. The explorer still hides protected directories and file types and stays inside the configured root.

## Layout

- **Toolchain strip** — checks which engineering executables and Python packages are available in the JARVIS backend environment. A missing command is shown as unavailable; the UI does not assume it is installed.
- **Project Explorer** — browses the configured JARVIS workspace. Hidden paths, secrets, virtual environments, caches, model directories, logs and runtime data are excluded.
- **Terminal** — runs a fixed list of read-only diagnostics (system info, RAM/disk, Git status/log, Ollama models, JARVIS service status and HDL tool versions). There is no arbitrary shell command box.
- **Code Editor** — reads bounded UTF-8 source files. The embedded editor does not overwrite existing files. The "Save as new file" action creates a Permission Guardian request; the new file is written only after the user approves it.
- **Schematic Lab** — previews local PNG/JPEG/WebP/PDF exports and offers approval-gated launch requests for KiCad, KLayout and ngspice.
- **Waveform Viewer** — parses scalar/vector value changes from a local VCD file and draws up to 16 signals in the browser. For larger simulations, use GTKWave.
- **Engineering Copilot** — answers engineering questions using the configured JARVIS model and has a separate web-research action for current information.
- **Quick links** — open the existing VLSI/ASIC, Quantum, Research and Vision workspaces. Those pages remain separate modules.

## Backend endpoints

All workbench endpoints require the local JARVIS bearer token:

- `GET /workbench/status`
- `GET /workbench/files?path=.`
- `GET /workbench/file?path=relative/file.py`
- `POST /workbench/diagnostic` with a registered diagnostic ID
- `POST /workbench/file-proposals` to request creation of a new workspace file

## File and terminal boundaries

- File browsing is restricted to the configured workspace root.
- The explorer omits hidden paths and protected locations such as `.env`, `.venv`, `.git`, `node_modules`, `data`, `logs` and `models`.
- The editor only reads approved UTF-8 text/code types up to 128 KiB.
- New files are limited to 24 KiB and supported source/document formats. Existing files are never overwritten by the embedded editor.
- A new file must be approved separately in the Permission Guardian; pending approvals expire after five minutes.
- The terminal panel only accepts registered diagnostic IDs. Each runs a fixed argument array with `shell=False`; arbitrary shell commands are not accepted.
- EDA applications are opened through the existing per-action approval flow. Missing applications are reported by the agent runtime.
- Schematic previews and VCD files are read locally in the desktop renderer; they are not uploaded by these preview tools.

## VCD support

The built-in parser reads common `$var` declarations, timestamps, scalar changes (0/1/x/z) and binary vector changes. The display is intended for quick inspection and is capped to 5 MiB and 16 signals. Use GTKWave for full-featured signal search, buses, large traces and advanced VCD/FST workflows.

## Validation

The workbench backend unit tests cover path confinement, protected files, bounded file reading, diagnostic allowlisting, approval-gated new-file proposals and toolchain detection. The dashboard JS and Electron main/preload files are checked by GitHub Actions. The target Rocky Linux desktop must still be tested with its own workspace contents and installed EDA tools.
