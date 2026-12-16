# JARVIS Browsing, Voice Diagnostics and Permission Guardian

## Internet research

JARVIS's research tool makes outbound HTTPS requests from the local backend. It tries providers in this order:

1. Configured SearXNG instances.
2. Optional Brave Search API when `BRAVE_SEARCH_API_KEY` is set.
3. Keyless DDGS metasearch fallback when the earlier providers return no results.

Research output includes source titles, URLs, snippets and a local-model summary. The results should be checked against their linked sources; search snippets are not proof that a claim is correct.

## Google Search

The agent understands requests such as:

- `Google the latest semiconductor packaging trends` — runs JARVIS web research and returns sourced findings.
- `Research recent open-source EDA releases` — searches the configured public web providers.
- `Open Google for STM32 CAN bus examples` — asks for approval, then opens that query in the system's default browser at Google Search.

The direct browser action opens Google's public search page. It does not scrape Google result HTML or sign into a Google account.

Google's official documentation says Custom Search JSON API is closed to new customers and existing customers must transition before January 1, 2027. The project therefore does not depend on that API for a new installation. If the user wants a Google-owned API for a future implementation, check Google's current product availability first.

## Optional Brave Search API

The application works without a Brave key. To use Brave as an additional provider, create a key at the Brave Search API dashboard and put it in the local `.env` file:

```dotenv
BRAVE_SEARCH_API_KEY=your_key_here
```

Never commit the value or paste it into chat. Brave requires an activated plan; its current pricing page lists $5 in monthly credits, but activating a plan requires a payment method. Leave the setting blank to keep using SearXNG/DDGS without a paid API key.

## Permission Guardian

The Permission Guardian records:

- A state-changing tool's request, risk category, reason, preview and expiry.
- Whether the user approved, rejected or allowed the request to expire.
- A short outcome for registered tool actions and web-research calls.

The event log is stored in the local ignored `data/permission_guardian.jsonl` file with owner-only permissions. It does not record the full argument dictionary, API token, Google query history, or file contents.

The dashboard polls pending requests. When a new request appears, the trusted Electron preload sends a small notification event to the Electron main process, which shows a native desktop notification. The notification only brings attention to the pending request; approval still happens in the JARVIS Permission Guardian UI.

Pending agent approvals expire after five minutes and are held in process memory. Restarting JARVIS invalidates outstanding approval tokens. The event log remains for audit.

GitHub self-improvement proposals have their own exact-diff approval queue under **Self-Modification**. A separate approval must be given for each GitHub patch. The only write target is the feature branch; the default branch is blocked.

## Voice readiness and repair

`GET /voice/status` now reports the exact state of the speech services, including:

- Whether the Vosk package imports inside the same Python virtual environment as JARVIS.
- The configured model path.
- Whether Vosk's required `am/final.mdl` and `conf/model.conf` files are present.
- Which eSpeak/eSpeak NG executable is visible to the systemd user service.

For a fresh or incomplete install, run:

```bash
cd ~/Works/Darshan-JARVIS-2.0
bash scripts/setup_voice.sh
systemctl --user restart jarvis.service
```

Then verify the endpoint and inspect its diagnostic message from the desktop UI. This does not grant microphone permission by itself; Electron must allow audio capture for the local JARVIS origin and the physical microphone must be available to the signed-in GNOME session.

## Image paste and screen understanding

The **Vision & Screen** workspace and the normal Text Chat composer accept images by:

- Pasting a screenshot or image with `Ctrl+V` into the prompt.
- Dragging an image onto the Vision drop zone.
- Selecting PNG, JPEG or WebP files.
- Clicking **Capture Screen / Window**, then choosing a preview.

The Electron main process uses `desktopCapturer.getSources()` behind a trusted preload bridge. The renderer never receives Node.js access or arbitrary source capture APIs. On Linux with PipeWire, Electron may return the single source chosen through the desktop portal; under other desktop configurations it may return multiple windows/screens for the user to choose.

The selected source is attached as one static JPEG image. This is not continuous screen streaming. It is captured only after a user clicks the capture button. JARVIS does not watch the desktop in the background.

Images are kept in the renderer's in-memory attachment list until the user removes them or closes the app. They are sent to `POST /chat` only after **ASK JARVIS** is pressed. The backend does not write image files to the workspace or model log. Images are sent to whichever provider is configured in `.env`; with the default `AI_PROVIDER=ollama`, image analysis stays on the local Ollama server. If a cloud provider is selected, its image-input and data policies apply.

The backend accepts at most four attachments, with a maximum of 5 MiB per image and 12 MiB combined. Accepted formats are PNG, JPEG and WebP; MIME type and file signatures are checked before sending the image to the model. The current vision status endpoint checks the configured Ollama model's `vision` capability through `/api/show`.

The default `qwen3.5:2b` model must report `vision` in its Ollama capabilities. If it does not, use an image-capable model and update `OLLAMA_MODEL` locally. Do not assume that every text-only model can inspect images.

## Network boundary

The JARVIS FastAPI service and Ollama remain bound to loopback. Outbound web research does not require exposing port 8787 or 11434. Do not port-forward either service to the public Internet. For remote use, deploy a separate authenticated service behind a VPN/reverse proxy with TLS and explicit inbound controls.
