# DARSHAN JARVIS 2.0

Local-first personal engineering AI for **Rocky Linux 10**, with a compact floating assistant and an expandable engineering dashboard.

## Installation

### Rocky Linux 10

The compact desktop assistant is on the `jarvis/reliability-foundation` branch while PR #1 is under review. Clone that branch (not `main`) to install this version:

```bash
git clone --branch jarvis/reliability-foundation --single-branch https://github.com/Darshan-electronics/Works.git
cd Works/Darshan-JARVIS-2.0
bash scripts/install_rocky.sh
```

The installer prepares Ollama, Python dependencies, a local access token, a user
systemd service, and a GNOME autostart entry. It also runs the Python checks. The
compact JARVIS command bar appears after you sign in to GNOME. The full dashboard
is not loaded in the background at login; open it from the popup when needed.

The popup is the default interface for text commands and push-to-talk voice.
Use `Alt + Space` to reopen/focus it; if GNOME reserves that shortcut, JARVIS
tries `Ctrl + Alt + Space`. The tray icon remains the fallback.

The backend is managed by the user systemd service. The desktop autostart waits
for it instead of launching a second server process. The startup launcher does
not request `sudo`; Electron's Linux sandbox helper is configured once by the
installer.

Rocky Linux 10 uses **Ptyxis** as its GNOME terminal replacement. JARVIS checks
for `ptyxis` first when you ask it to open the terminal, then tries other
installed terminal emulators. If none is found, install the native terminal
with `sudo dnf install ptyxis`.

JARVIS also supports an approval-gated safe command runner. Ask it to run a
command explicitly, for example `run command pwd`, `run command ls -la`,
`run command git status`, or `run command ollama list`. JARVIS displays the
exact command and working directory for your approval before it runs. Commands
run as your normal user, in the configured JARVIS workspace, without a shell.
Shell chaining, pipes, redirects, scripts, arbitrary interpreters, `sudo`,
package installation, file deletion and system-service changes are blocked.
Open the terminal yourself for commands outside this safe allowlist.

Website requests are handled separately from application launches. For example,
`open youtube in brave browser` opens `https://www.youtube.com` in the Brave
executable, while `open github` uses the system default browser. Website
launches accept HTTP/HTTPS URLs only and reject local/internal hosts and
embedded credentials.

For an existing installation, enable/update desktop startup without rerunning
the full model setup:

```bash
cd ~/Works/Darshan-JARVIS-2.0
bash scripts/enable_desktop_autostart.sh
```

The graphical app starts after you sign in to GNOME. A desktop window cannot be
shown before a graphical user session has started; the backend service can run
earlier in the boot process.

### Ubuntu

```bash
curl -fsSL https://raw.githubusercontent.com/Darshan-electronics/Works/main/Darshan-JARVIS-2.0/scripts/bootstrap_ubuntu.sh | bash
```

The bootstrap clones/updates the repository and runs the Ubuntu setup.

Both installers use Ollama with Qwen 3.5 2B by default. Keep the API bound to
localhost; configure remote access separately with a private overlay network.

The setup installs the core stack: Python/venv, FastAPI/Uvicorn, Ollama, Qwen 3.5 2B (lightweight default), embeddinggemma, Qiskit + Aer, KiCad/kicad-cli when available, Verilator, Icarus Verilog, Yosys, document-generation libraries, SQLite memory/knowledge, the engineering factory, quantum engine, paper-trading engine, and the dashboard.

It creates a strong local `.env` token **only if one does not already exist**, compiles the application, starts JARVIS on localhost, and opens the dashboard.

## Desktop popup and full dashboard

At GNOME login, JARVIS opens as a compact floating command bar. Type into its
prompt, click the microphone to start push-to-talk recording and click again to
send, or expand the panel to see the conversation and approval controls. Use
**Open Dashboard** for the full workspace. The popup can also be hidden and
reopened with `Alt + Space` (or `Ctrl + Alt + Space` if GNOME reserves it).

The full dashboard remains available at `http://127.0.0.1:8787` and opens to
**Hybrid Voice V3**, a voice-first interface combining an orange holographic JARVIS core, Mission Control status cards, multimodal shortcuts and the Engineering Workbench:

- Voice Mode is the actual default landing page, with a central animated microphone core, recording/speaking states, live transcript, JARVIS reply and approval controls.
- Orange/amber holographic theme across the app, with a redesigned header and grouped workspace navigation.
- Live status cards for AI, web research, vision, speech input/output and pending approvals.
- Direct shortcuts to Text Chat (image attachments), Vision & Screen capture, Engineering Workbench and Mission Control.
- Multimodal text command on the voice landing page, routed through the same permission-controlled agent endpoint and spoken aloud when speech output is enabled.
- Mission Control V2 remains available as a separate overview page. Engineering Workbench and all existing VLSI / ASIC, Quantum, Research, Business, Paper Trading, Permission Guardian and Self-Modification modules remain available.
- Cache-control headers and a versioned Electron launch URL prevent an older dashboard from being reused.

When opened locally, the dashboard obtains a session token automatically from `/ui/session`. You normally do not need to paste a token. The UI build label in the header reads **HYBRID VOICE · V3** when the new dashboard is loaded.

## Application architecture

JARVIS keeps the existing service/API surface stable while separating model
routing and third-party integrations into focused packages:

- `app/modules/model_gateway.py` chooses from the registered agent tool
  catalogue, validates the model response, retries one invalid plan, and fails
  closed. It never executes tools; `app/services/agent_runtime.py` retains
  validation, risk classification, approval and execution.
- `app/adapters/stt_vosk.py` owns offline Vosk model loading, PCM validation
  and WAV decoding.
- `app/adapters/tts_piper.py` owns Piper synthesis and eSpeak NG fallback.
- `app/adapters/vision_payloads.py` converts validated image attachments into
  provider-specific Ollama and OpenAI-compatible payloads.
- `app/services/voice_service.py` is the stable orchestration facade used by
  the API. Speech input and output health are reported independently.

The floating assistant supports live push-to-talk and attached WAV recordings.
Attached audio must be uncompressed mono, 16-bit PCM at 16 kHz; it is transcribed
locally by Vosk and the transcript is sent through the normal permission-aware
JARVIS agent path. While JARVIS is speaking, starting a microphone recording
interrupts playback (barge-in). No raw audio file is persisted by this endpoint.

## Capabilities

### AI
- Local Qwen 3.5 2B chat/reasoning (change `OLLAMA_MODEL` to use another installed model)
- Local embeddings
- SQLite-backed knowledge and memory
- Source-backed learning
- Keyless DDGS metasearch fallback; SearXNG can be added as a preferred local search source

#### Model provider switching

Ollama is the default and needs no API key. To use a cloud provider later, edit
`.env`, set the provider, add its key and model identifier, then restart JARVIS:

| Provider | `AI_PROVIDER` | Required settings |
|---|---|---|
| Ollama | `ollama` | `OLLAMA_MODEL` |
| OpenAI | `openai` | `OPENAI_API_KEY`, `OPENAI_MODEL` |
| NVIDIA API (OpenAI-compatible) | `nvidia` | `NVIDIA_API_KEY`, `OPENAI_COMPATIBLE_MODEL` |
| OpenRouter (OpenAI-compatible) | `openrouter` | `OPENROUTER_API_KEY`, `OPENAI_COMPATIBLE_MODEL` |
| Other compatible endpoint | `openai_compatible` | `OPENAI_COMPATIBLE_BASE_URL`, `OPENAI_COMPATIBLE_API_KEY`, `OPENAI_COMPATIBLE_MODEL` |

Do not place API keys in source files, frontend code, Android builds, or GitHub.
Provider APIs may be rate-limited or billable; check the provider's current terms.

### Engineering Factory
A project request can generate:

- project plan JSON
- BOM CSV
- architecture SVG
- KiCad PCB draft
- DOCX report
- PDF report
- PowerPoint presentation
- validation report

PCB output is a **draft**. Verify footprints, pin mapping, ERC/DRC, power integrity and manufacturing outputs in KiCad before fabrication.

### VLSI / ASIC
The installed open-source toolchain supports workflows around:

- Verilog / SystemVerilog
- Icarus Verilog
- Verilator
- Yosys
- KiCad

OpenROAD/OpenLane, Vivado, Quartus, LTspice and vendor SDKs remain separate optional installations.

### Quantum Engineering
- quantum algorithm analysis
- Qiskit simulation
- Bell-state simulation
- quantum-VLSI partitioning
- control/readout architecture planning
- ADC/DAC and FPGA/ASIC interface planning
- cryogenic-electronics research planning

### Trading
Paper trading only by default:

- $20 paper account
- risk limits
- reward/risk checks
- paper positions
- history
- backtesting

It does not promise profits and does not place real-money orders.

### Business workspace
The local dashboard provides a starter CRM and follow-up tracker:

- lead/contact records with stages, sources and notes
- tasks linked to leads, due dates and priorities
- meeting/research notes
- overview counts for open and overdue tasks
- a Business Desk question box that answers from the stored records

Records stay in the local SQLite database. Business-record prompts use Ollama
by default; cloud models are blocked from receiving CRM data unless
`BUSINESS_DATA_TO_CLOUD=true` is explicitly enabled in `.env`. This foundation
does not send email, messages, invoices, payments or social posts.

### Android / voice / alerts
The repository contains an Android companion foundation, optional voice and phone-alert infrastructure, and secure webhook handling. Phone calls require an external telephony provider and usually incur charges; local Ollama alone cannot place PSTN calls.

## Start manually

```bash
cd ~/Works/Darshan-JARVIS-2.0
source .venv/bin/activate
./scripts/start.sh
```

Logs:

```
logs/jarvis.log
logs/ollama.log
```

## Security and remote access

JARVIS binds to `127.0.0.1:8787` by default. Ollama stays on
`127.0.0.1:11434`.

Do **not** expose either port directly to the public Internet and do not use
Tailscale Funnel for this private home-server setup.

### Remote Android access with Tailscale

1. Install Tailscale on the Rocky Linux server and your Android phone.
2. Sign in to the same tailnet on both devices.
3. Start JARVIS and verify `http://127.0.0.1:8787/health` locally.
4. On Rocky Linux, run:

```bash
sudo tailscale serve --bg 8787
tailscale serve status
```

5. Copy the HTTPS `*.ts.net` address shown by Tailscale Serve into the Android
   app's **Server URL** field. Enter the local JARVIS access token from the
   server's `.env` file into the app's token field. Never paste that token into
   chat or commit it to GitHub.

Tailscale Serve keeps the service inside your tailnet and terminates HTTPS for
the tailnet hostname. The phone must remain connected to Tailscale. Remote
browser login is not enabled yet; use the Android companion for remote access.

Consequential actions require confirmation, live financial execution is disabled
by default, and cybersecurity functions are defensive-only.

## Repository

```
https://github.com/Darshan-electronics/Works/tree/jarvis/reliability-foundation/Darshan-JARVIS-2.0
```

For local terminal development with Codex CLI, see [docs/LOCAL_TERMINAL_ACCESS.md](docs/LOCAL_TERMINAL_ACCESS.md).


## Standalone desktop app

After installation, launch **DARSHAN JARVIS 2.0** from the GNOME application menu, or run:

```bash
cd ~/Works/Darshan-JARVIS-2.0
bash scripts/start_desktop.sh
```

The Electron shell starts the compact floating command bar as its own window. Open the full dashboard from the popup when you need the larger workspace.

## Voice-first desktop interface

The full Electron dashboard opens on **Voice Mode**. The compact popup has its own push-to-talk microphone: click once to record and click again to transcribe and send the request through the local JARVIS agent. Audio is processed by the local Vosk recognizer, and replies use the configured Piper voice with eSpeak NG fallback. Text input is always available in the popup.

On a fresh install, prepare the offline voice engines once:

```bash
cd ~/Works/Darshan-JARVIS-2.0
bash scripts/setup_voice.sh
systemctl --user restart jarvis.service
```

The setup downloads the lightweight 36 MB Vosk Indian-English model and installs eSpeak NG. This is an offline/basic synthesized voice, not a neural or celebrity voice. The Vosk small Indian-English model is lightweight but less accurate than the larger 1 GB model; see the upstream [Vosk model list](https://alphacephei.com/vosk/models).

The desktop must have a working microphone and GNOME/Electron microphone permission. Click the microphone once to start recording and again to stop and send. JARVIS speaks the response when **VOICE ON** is enabled. The UI reports speech input and output readiness separately.

## Local agent and tool execution

The **PLAN / DEBUG / EXECUTE** command-console action routes requests through a permission-controlled tool registry. It supports public web research, system status, workspace inspection, fixed read-only diagnostics, approved application launches, tests, and the **Project Engineer** repair workflow.

Say "there is an error in the JARVIS project", "debug the voice service", or "change the master code". Project Engineer indexes the eligible source tree, searches file contents for error symbols, inspects relevant modules and tests, and prepares a bounded multi-file diff. The exact patch is shown in Permission Guardian and nothing changes until you approve it. After approval, JARVIS applies the patch on `jarvis/reliability-foundation`, checks file hashes and Git state, runs the self-audit, and automatically restores the touched files if verification fails. Successful edits remain local and uncommitted for your review; JARVIS does not push them automatically.

Project source is sent to local Ollama by default. Cloud code review is blocked unless you explicitly set `JARVIS_ALLOW_CLOUD_CODE_REVIEW=true` in the ignored local `.env`. The project repair tool does not run arbitrary model-generated shell commands.

See [docs/AGENT_TOOLS.md](docs/AGENT_TOOLS.md) and [docs/PROJECT_ENGINEER.md](docs/PROJECT_ENGINEER.md) for prompts, repair scope, approval flow and security boundaries.

## Mission Control Engineering Workbench

The **Engineering Workbench** combines the Mission Control layout with an engineering workstation: a workspace file explorer, bounded source editor, fixed read-only terminal diagnostics, live toolchain detection, KiCad/KLayout/ngspice launch shortcuts, a local schematic/PDF preview, a VCD waveform viewer and a right-side Engineering Copilot. Existing VLSI/ASIC, Quantum, Research, Vision and Permission Guardian pages remain available as separate modules.

The integrated terminal intentionally exposes only named read-only diagnostics, not arbitrary shell strings. Existing workspace files can be opened in the embedded source inspector; saving a new file requests individual approval through Permission Guardian and never overwrites an existing file. EDA applications also use the normal per-action approval flow. See [docs/ENGINEERING_WORKBENCH.md](docs/ENGINEERING_WORKBENCH.md).

## Vision, image paste and screen context

The desktop **Vision & Screen** workspace and normal Text Chat composer accept pasted images (`Ctrl+V`), file attachments and drag-and-drop. **Capture Screen / Window** opens the Electron desktop source picker and attaches a single still screenshot after the user chooses a source. JARVIS then analyzes the image alongside the prompt using the configured vision-capable model. It does not continuously monitor the screen. The backend validates image type and size, and does not save image files to the JARVIS workspace. See [docs/BROWSING_AND_PERMISSIONS.md](docs/BROWSING_AND_PERMISSIONS.md).

## Internet research, Google and Permission Guardian

JARVIS can search public web sources using SearXNG, an optional Brave Search API key, and a keyless DDGS fallback. Say **"Google the latest ..."** for sourced web research, or **"Open Google for ..."** to open a browser search after explicit approval. The project does not depend on Google's Custom Search JSON API because Google has closed it to new customers; see [docs/BROWSING_AND_PERMISSIONS.md](docs/BROWSING_AND_PERMISSIONS.md).

The **Permission Guardian** monitors protected agent actions, records requests and user decisions, and sends a native desktop notification when you need to approve something. The notification never grants permission; approve or reject the request in JARVIS. Recent tool activity and permission decisions are shown in the Guardian panel.

Optional Brave setup: place `BRAVE_SEARCH_API_KEY` in the local ignored `.env` file. No key is needed for the SearXNG/DDGS fallback.

## Self-improvement and GitHub approval

The **Self-Modification** workspace can run a read-only self-audit and prepare one-file source patches for review. The complete diff is shown before an explicit approval commits the exact patch to `jarvis/reliability-foundation` in the existing draft PR. The default branch is blocked, and secrets/runtime data are excluded. Configure GitHub CLI credentials with `gh auth login` or use a local `GITHUB_TOKEN` with repository Contents write permission. See [docs/SELF_IMPROVEMENT.md](docs/SELF_IMPROVEMENT.md).

A broad "fix yourself" request triggers an approved read-only audit; it does not silently rewrite source. Patch content still needs to be prepared and reviewed one file at a time. GitHub Actions and the draft PR should be checked after each approved commit.

## Instagram creator automation roadmap

See [docs/CREATOR_AUTOMATION.md](docs/CREATOR_AUTOMATION.md) for the planned research-to-Reels pipeline: dated trend research, original ideas and scripts, video production, rights checks, review queue, scheduled publishing and analytics. The initial target is 3–4 Reels per day only when enough original, approved content is ready.

Instagram publishing is not connected yet. It requires a professional Creator/Business account, Meta OAuth consent, an approved publishing permission, secure token storage and a public HTTPS media host for Meta to fetch the video. The first release will create drafts and require approval; auto-publishing can be enabled later as an explicit opt-in. Revenue is not guaranteed and depends on account eligibility, audience and monetization policies.

## Reference architecture

See [docs/REFERENCE_ARCHITECTURE.md](docs/REFERENCE_ARCHITECTURE.md) for how OpenUltron, OpenDex and Aura informed the JARVIS design, the risk policy, and the staged roadmap.
