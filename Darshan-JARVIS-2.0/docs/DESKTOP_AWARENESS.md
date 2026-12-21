# Desktop screen awareness, floating control and privacy

## Default behaviour

Screen awareness defaults to ON every time the JARVIS desktop app starts. Turning it off pauses capture for the current session; the next app/desktop launch starts it ON again. The compact floating assistant starts visible on every launch; Hide closes it for the current session, and Alt+Space reopens/focuses it. If the desktop reserves Alt+Space, JARVIS falls back to Control+Alt+Space. The full dashboard stays hidden until you choose Open Dashboard. The desktop helper captures a reduced JPEG snapshot of the primary display approximately every five seconds and keeps only the newest frame in memory. It does not continuously upload a screen recording or send frames to the model in the background.

When the user speaks or types a request, the most recent fresh frame is attached to that request. Turning Screen View off stops capture and prevents screen images from being attached. Hiding the floating control only hides the widget; it does not turn off screen awareness. The tray menu can show the widget again, open the main JARVIS window, toggle screen awareness or quit JARVIS.

## Linux screen permission

The first screen capture may display the operating system's screen-sharing chooser. JARVIS cannot bypass that operating-system permission. On supported Wayland desktops, Electron 46's persistent desktop-capture permission mode is used and the returned restore token is encrypted with Electron safeStorage before it is saved under the JARVIS user-data directory. This implementation uses the Electron 46 beta API; replace it with the matching stable Electron 46 release when it ships. A later session can reuse the saved grant without asking you to select the screen again when the desktop portal supports persistent screen-cast permissions and the keyring is available.

If the portal does not support persistent grants, the OS permission was revoked, or secure token storage is unavailable, screen view reports the limitation and requires a manual retry through the Screen View toggle. On Wayland, the compositor controls topmost positioning and window placement; the tray icon remains the reliable way to show or hide the floating helper.

## Privacy and AI provider

The latest screenshot stays in the desktop helper's memory until the user sends a request. With the default local Ollama provider, the prompt image is processed by the local model. When a cloud AI provider is selected, the screenshot is sent to that configured provider along with the prompt. The cockpit and floating widget label this difference. Disable Screen View before sending a request that must not include the desktop.

The JARVIS web-research tool is enabled by default unless `WEB_RESEARCH_ENABLED=false` is set in the private `.env`. Web research uses configured SearxNG endpoints and the DDGS fallback. This is separate from the AI reasoning provider: the default reasoning provider remains local Ollama.

## Approval policy

Ordinary local actions, public web research, launching registered applications, read-only diagnostics, running tests, self-audits, and creation of new non-privileged workspace files run without an approval prompt. Safe project repairs are applied only on the approved JARVIS feature branch and only after source-path validation, clean-file/hash checks and post-change checks; failed checks roll changes back.

Files or paths identified as administrator, security, credential, certificate, private-key, SSH, sudoers, systemd or polkit material remain approval-gated. System-level writes outside the JARVIS workspace are not exposed by the ordinary file tools. Remote GitHub writes and other external account or consequential actions keep explicit confirmation because they modify external state.

## Floating control

The frameless JARVIS helper is a compact HeyNixi-inspired command bar with a prompt field, push-to-talk microphone, conversation history, explicit approve/cancel controls for agent actions, Screen View and a route to the full dashboard. Expand/collapse changes the same floating window rather than opening another window. The microphone is activated only by clicking it; the widget does not continuously record audio. The most recent screen frame is attached only when a request is sent and Screen View is enabled. Hide closes the helper for the current session; Alt+Space shows it and focuses the prompt. Use the tray icon if the desktop environment reserves the shortcut. On X11, Electron can position the helper at the bottom-right and keep it above other windows; on Wayland, GNOME/the compositor decides whether an app can set position or always-on-top.
