# Creator Automation: Research → Original Reels → Review → Instagram

## Goal

Build a JARVIS creator workspace that can research an approved topic, propose ideas, write scripts, produce original vertical videos, prepare captions, schedule publishing, and learn from post analytics. The initial user target is **3–4 Reels per day**, but the system must not publish low-quality filler merely to hit a quota.

This document describes the planned integration. **It is not a connected Instagram account and does not yet publish anything.** Publishing remains disabled until the account is connected through Meta OAuth and the user enables a schedule.

## User-facing workflow

1. **Research brief** — user gives a topic, audience, language, tone, format, or asks JARVIS to research ideas.
2. **Trend scan** — gather dated, attributable signals from permitted public sources (web search, official announcements, product releases, public industry sources and creator-provided links). Store source URLs, dates and a short evidence note. Do not scrape logged-in Instagram pages or evade platform controls.
3. **Idea board** — produce a ranked list with audience, hook, novelty, evidence, production effort, rights notes and a confidence label. Ask the user to choose or approve a batch.
4. **Original script** — write a hook, concise narration, scene list, on-screen text, CTA, caption and source notes. Fact-check factual claims.
5. **Asset and video production** — use user footage, original graphics, generated assets, or properly licensed footage. Record the source/licence for every external asset. Render vertical MP4 at 9:16 with captions and safe margins.
6. **Preflight** — verify duration, dimensions, codec, audio, caption, spelling, source/rights record, duplicate similarity and any sensitive claims. Reject missing rights or unverified claims.
7. **Approval queue** — show a preview, caption, source list, selected account, intended publish time and content warning. User may edit, approve, reject or reschedule.
8. **Scheduling / publishing** — only a connected professional Instagram account can be used. Create a media container, wait for processing to finish, then publish. Record the returned media ID and permalink.
9. **Analytics loop** — collect available insights (reach, plays/views, watch time/retention where available, shares, saves, comments, follows/profile activity). Compare content formats and posting slots. Recommend changes; do not claim guaranteed virality or earnings.

## Initial cadence

- Target: **3 posts/day**, with an optional fourth only when the queue contains four independently useful, approved videos.
- Space posts through the day using account insights and user-defined quiet hours. Do not hard-code "best times" before we have account-specific evidence.
- Keep a rolling queue. If there are not enough original, rights-cleared, fact-checked videos, skip the slot and explain why.
- Include a one-click pause switch and a per-post cancellation path.
- Default state: drafts require explicit approval. A later opt-in may enable scheduled auto-publishing for pre-approved series and categories, with daily caps, a spending limit for paid generation services, and immediate pause/disable controls.

## Instagram integration

Use Meta's official Instagram API, not browser automation, password storage or unofficial private endpoints.

- Use the **Instagram API with Instagram Login** for a professional Creator or Business account when it fits the account. Meta's changelog says the newer Instagram Login flow does not require a Facebook Page and defines Instagram business permissions including basic access and content publishing.
- The older Facebook Login flow requires a Facebook Page linked to the professional Instagram account. Choose one supported OAuth path and implement only the scopes it needs.
- The user signs in on Meta's own OAuth consent screen. Never ask for or store the Instagram password, one-time codes or recovery codes.
- Store and refresh tokens server-side. Keep them out of Git, logs, prompts, frontend JavaScript and chat. Prefer OS keyring/secret storage or encrypted server-side secrets over plaintext environment files for production.
- For Reels, the server must provide Meta a media URL it can fetch. Upload to a dedicated object store with short-lived, signed access where compatible, or another user-approved HTTPS media host. Do not expose the JARVIS API or Ollama port publicly.
- Publishing is a two-stage operation: create media container, poll its processing state, then call media publish. Persist each step to make retries idempotent and avoid duplicate posts.
- Validate the media file before uploading: MP4/MOV, H.264/HEVC video, AAC audio, vertical 9:16 preferred, compliant frame rate/bitrate/duration/file size. Keep specs versioned with the Meta API docs.

## Internet and hosting model

The current JARVIS backend binds to 127.0.0.1. That is suitable for local use and outbound internet research, but not for inbound Meta webhooks or a reliable 24/7 publishing service.

For production scheduling:
- Keep Ollama and personal files on the local workstation if desired.
- Use an internet-connected worker/service for scheduled jobs, OAuth callbacks, webhook handling and temporary media hosting; or use an always-on server with secure inbound HTTPS.
- Keep the JARVIS dashboard private behind a VPN such as Tailscale. Do not forward port 8787 or Ollama's 11434 port to the public internet.
- Make job execution persistent, observable and restart-safe. A laptop that sleeps or loses internet cannot guarantee scheduled publishing.

## Monetization and rights

- Revenue is not guaranteed. Eligibility depends on the account, location, current Meta monetization products and policy status. JARVIS should show eligibility as **unknown** until checked in the user's Instagram account status / professional dashboard.
- Prioritize original, useful content created by the user or produced for the account.
- Do not download and repost other creators' viral videos as a content farm. Use only footage/assets the user owns, has licensed, or can lawfully use. When third-party footage is licensed, add substantial original commentary or analysis and keep the licence record.
- Label sponsorships, paid partnerships, affiliate relationships and generated endorsements accurately.
- Possible revenue pathways to evaluate (not promises): eligible Meta creator monetization, disclosed affiliate links, sponsorships, services/products and lead generation.

## Required data model (planned)

- creator_accounts: provider, account ID, handle, account type, granted scopes, encrypted token reference, token expiry, connection status.
- research_runs: query, audience, sources, published dates, event dates, scan time, evidence notes.
- content_ideas: concept, hook, differentiation, evidence, confidence, rights notes, status.
- content_assets: local/object-store path, checksum, origin, licence/consent, generated-by metadata.
- video_drafts: script, captions, render settings, preview file, validation report, approval status.
- publish_jobs: account, scheduled time, idempotency key, container ID, processing state, published media ID, permalink, retries, errors.
- post_analytics: time window, metrics, source timestamp, metric availability.
- automation_settings: daily cap, allowed topics, language, quiet hours, approval mode, pause switch, generation budget.

## Implementation milestones

1. Offline creator workspace and draft calendar; no account writes.
2. Research and idea generation with dated sources and source attribution.
3. Script, caption, asset-rights ledger and video render pipeline.
4. Meta OAuth connection and account capability/permission test.
5. Draft-to-container upload and processing status, still no final publish.
6. Explicitly approved test Reel; verify remote processing and permalink.
7. Scheduler, idempotency, retry controls, analytics and global pause.
8. Optional auto-publish only after the user opts in and the pipeline has completed real account tests.

Do not mark a milestone complete until it is tested against the real account and the test result is recorded.
