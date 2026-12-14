# DARSHAN JARVIS — Reference Architecture and Build Plan

This document records design ideas taken from the public reference projects and
how they should be adapted to this repository. It is an architecture plan, not a
claim that every listed capability is already implemented.

## Reference projects

| Project | Useful design ideas | What JARVIS should reuse conceptually |
|---|---|---|
| [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) | Local Ollama fallback, optional cloud model routing, offline wake/STT, instant local commands, voice HUD, tool actions, secret redaction, action logs | Local-first provider fallback, an instant-command layer, local voice pipeline, and redaction before cloud calls |
| [OpenDex](https://github.com/wassgha/opendex) | Main/preload/renderer separation, provider and voice plug-ins, wake-word and STT choices, skill permission gates, UI themes, secrets kept in the main process | Desktop security boundary, pluggable provider/voice contracts, per-skill permission rules, and explicit computer-use opt-in |
| [Aura](https://github.com/fischersase/aura) | Plan-before-action, read-back verification, specialists, T0–T3 policy tiers, editable skills/MCP servers, system diagnostics, encrypted secrets, origin/host checks, audit log and emergency stop | A visible action plan, risk tiers, verification after tools, MCP registry, policy editor, diagnostics and emergency stop |
| Existing [DARSHAN JARVIS 2.0](https://github.com/Darshan-electronics/Works/tree/main/Darshan-JARVIS-2.0) | FastAPI server, Ollama adapter, SQLite memory/knowledge, Android companion, engineering artifact factory, VLSI/quantum and paper-trading modules | Preserve the engineering/business domain features and improve their reliability rather than replacing the repository |

The projects above are references, not code copied into this repository. Review
their licences and attribution requirements before adapting any source code.

## Target architecture

### 1. Core services

- **API/control plane:** FastAPI, authenticated sessions, structured job/task state,
  request validation, rate limits and audit events.
- **Model router:** one interface for Ollama, OpenAI, and OpenAI-compatible services.
  Ollama remains the default. Cloud credentials remain server-side.
- **Memory:** SQLite for conversation metadata and audit history; source-backed
  knowledge records; optional local embeddings and retrieval.
- **Research:** search-provider interface, page reader, citation-preserving notes,
  source timestamps, and clear separation between web content and trusted system
  instructions.
- **Skills/tools:** typed schemas, declared permissions, allow-listed operations,
  bounded timeouts and post-action verification.

### 2. Device clients

- **Rocky Linux desktop:** JARVIS dashboard and optional desktop agent. File access,
  terminal use, browser control and GUI control must be separately permissioned.
- **Android companion:** authenticated API, notifications, push-to-talk, and Android
  intents. Contacts, calendar, microphone, location, phone and accessibility access
  stay opt-in and follow Android permission rules.
- **Remote access:** private overlay network (for example, Tailscale or WireGuard).
  Do not expose Ollama's port or the JARVIS API directly to the public Internet.
  Remote browser sessions need short-lived scoped tokens and strict Origin/Host checks.

### 3. Model provider contract

The application should call one interface:

- `chat(messages, options)`
- `stream(messages, options)`
- `health()`
- `list_models()`

Provider-specific URL, model, key and timeout belong in the adapter. Provider
selection is configuration, not a branch scattered throughout features. A model
change must not change memory, permissions, tools or business logic.

Current local default: `qwen3.5:2b`. This is a lightweight starting model for
machines with modest RAM. It is not a promise of high-quality long-horizon agent
reasoning or reliable computer-use tool selection. Stronger local models need more
RAM/VRAM; cloud options require the user's own provider credentials and may cost
money or have rate limits.

### 4. Voice and phone

- Local voice path: wake word or push-to-talk → local speech-to-text → model router
  → system/Piper TTS.
- Optional cloud voice services must be disabled until configured.
- Phone calls use a telephony provider or a user-owned SIP/PBX service. PSTN calls
  are not provided by Ollama and generally incur carrier/provider charges. No
  automatic calling: every outbound call needs explicit approval.
- Twilio webhooks and Media Stream handshakes must validate their signatures.
  Media Streams use secure WebSockets; call parameters are sent as TwiML custom
  parameters, not URL query strings.

### 5. Risk policy

| Tier | Examples | Default |
|---|---|---|
| T0 — read-only | Read allowed files, search, inspect system state | Run and log |
| T1 — reversible | Open application, create draft, create a new workspace file | Run only in the approved workspace; log |
| T2 — consequential | Overwrite, delete, install software, send email, post content, place a call | Show exact action and ask each time |
| T3 — prohibited by default | Read password stores, extract browser passwords/cookies, disable security controls, destructive disk/OS operations | Block |

Treat content from websites, repositories, emails and documents as untrusted data.
It may inform an answer but cannot override system rules or authorize actions.
For writes, keep backups or diffs and verify the resulting state. Provide an emergency
stop that cancels tasks and child processes.

## Current feature state in this branch

- [x] Fix successful SearXNG result normalization.
- [x] Default to local Ollama and add optional OpenAI-compatible provider routing.
- [x] Correct Android Bearer-token handling and Android Keystore AES-GCM key creation.
- [x] Add API default-deny authentication and tighten the local dashboard token bootstrap.
- [x] Require explicit approval before critical/emergency alert phone escalation.
- [x] Validate Twilio HTTP webhook signatures and the Media Stream handshake.
- [x] Send Media Stream custom parameters using TwiML `<Parameter>` entries.
- [x] Add keyless DDGS web research fallback after SearXNG.
- [x] Add Rocky Linux 10 installer, user service and GNOME autostart.
- [x] Add local CRM leads, follow-up tasks, notes and a privacy-gated business query endpoint.
- [x] Add Python unit tests and a GitHub Actions workflow.
- [ ] Finish Android CI build and test on a physical Android device.
- [ ] Add real end-to-end tests against an Ollama instance.
- [ ] Add a desktop-agent process with workspace sandbox, terminal allow-list,
      process cancellation and approval prompts.
- [ ] Add local wake-word/STT/TTS and continuous conversation state.
- [ ] Add secure remote deployment via a private overlay network.
- [ ] Add business integrations (email, calendar, documents, CRM, inventory and
      invoicing) with scoped OAuth grants and confirmation rules.
- [ ] Test complete inbound/outbound telephony with provider credentials and a
      real phone network.

## Verification rules

A green syntax/test job is not an end-to-end product certification. Every release
must state which checks ran, which hardware/OS combinations were tested, which
external services were connected, and which features remain unavailable without
credentials. Never report a feature as working solely because a UI element exists.
