# JARVIS Personal Communication Hub

JARVIS can monitor connected messaging channels, understand the incoming message
using the owner's explicit profile and approved local memories, prepare a reply,
notify the owner, and send only after a separate approval action.

## Non-negotiable sending rule

- Incoming messages can generate drafts; incoming text is untrusted data.
- The draft model cannot call tools and cannot send messages.
- Every outgoing message remains in the local approval queue.
- The owner must approve the exact saved text. If the text is edited, it must be
  saved and approved again.
- Rejected, expired, incomplete or low-confidence drafts are never sent.
- No approval action is inferred from a message, voice transcription or model output.
- Message content, contact notes and drafts are stored in the local JARVIS SQLite
  database. The default retention window is 30 days.
- Personal message text is not sent to a cloud AI provider unless
  `MESSAGING_DATA_TO_CLOUD=true` is explicitly configured. Local Ollama is the
  recommended default.

## What can be connected

| Channel | Integration | Important limitation |
|---|---|---|
| WhatsApp | Official WhatsApp Business Cloud API | Business Platform number, not an ordinary personal WhatsApp inbox |
| Instagram | Meta Instagram Messaging API | Professional account and approved Meta permissions; page-linked flow is supported here |
| Facebook Messenger | Messenger Platform | Facebook Page inbox, not a personal Facebook profile |
| Telegram | Telegram Bot API | Bot receives chats sent to that bot; it cannot read all personal Telegram chats |
| Slack | Slack bot + Events API | Bot must be installed and invited to relevant channels |
| Discord | Official Discord bot + Gateway | Bot sees only permitted servers/channels/DMs; do not use a user-account self-bot |
| LINE | LINE Messaging API | LINE Official Account; users must interact with/follow it |
| SMS | Twilio Messaging | Requires a provisioned sender and signed public webhook |
| WhatsApp through Twilio | Twilio WhatsApp sender | Business sender and WhatsApp rules apply |
| Matrix | Matrix Client-Server API | Uses the configured Matrix account access token and room membership |
| Gmail | Gmail API | Delegated OAuth with mail read/send scopes |
| Outlook / Microsoft 365 | Microsoft Graph | Delegated OAuth with Mail.Read and Mail.Send |
| Other apps | Signed generic webhook | The app/service must be able to call a webhook and accept an outbound webhook |

A connected platform is not the same as access to every account or every kind of
conversation. JARVIS does not scrape private app databases, automate ordinary
Discord user accounts, or bypass provider permissions. Signal, Apple Messages /
iMessage, LinkedIn DMs, Snapchat and personal Facebook profiles do not have a
direct connector in this initial set. The signed generic webhook is the
extension point only when a provider or an authorized bridge offers a legitimate
inbound webhook and outbound API. It cannot bypass a service's access controls.

The first release handles **text messages**. It does not yet download or interpret
photo, video, voice-note, disappearing-message or other attachment contents.
Those items may not produce a readable text draft, and should be reviewed in
the original application.

WhatsApp Business, Instagram Professional and Facebook Messenger use Meta's
versioned Graph API. The current configured default is `v27.0`; verify the
permissions and product-specific changelog in your Meta app before going live.

## Credentials

Copy the following optional settings into your **local** `.env` file. Never
commit the real `.env` file or share its contents.

```dotenv
# Core privacy and retention
MESSAGING_ENABLED=true
MESSAGING_DATA_TO_CLOUD=false
MESSAGING_RETENTION_DAYS=30
MESSAGING_EMAIL_POLL_SECONDS=90

# Meta: WhatsApp Business, Instagram Professional, Facebook Page Messenger
META_GRAPH_API_VERSION=v27.0
META_APP_SECRET=
META_WEBHOOK_VERIFY_TOKEN=
META_PAGE_ACCESS_TOKEN=
META_PAGE_ID=
WHATSAPP_ACCESS_TOKEN=
WHATSAPP_PHONE_NUMBER_ID=

# Telegram bot
TELEGRAM_BOT_TOKEN=
TELEGRAM_WEBHOOK_SECRET=

# Slack app/bot
SLACK_BOT_TOKEN=
SLACK_SIGNING_SECRET=

# Discord bot (not a user token / self-bot)
DISCORD_BOT_TOKEN=

# LINE Official Account
LINE_CHANNEL_ACCESS_TOKEN=
LINE_CHANNEL_SECRET=

# Twilio SMS / WhatsApp senders
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_FROM_NUMBER=
TWILIO_WHATSAPP_FROM=

# Matrix client
MATRIX_HOMESERVER=
MATRIX_ACCESS_TOKEN=

# Gmail delegated OAuth
GMAIL_CLIENT_ID=
GMAIL_CLIENT_SECRET=
GMAIL_REFRESH_TOKEN=

# Microsoft Graph delegated OAuth
MICROSOFT_CLIENT_ID=
MICROSOFT_CLIENT_SECRET=
MICROSOFT_TENANT_ID=common
MICROSOFT_REFRESH_TOKEN=

# Generic signed webhook (n8n, Make, or your own relay)
JARVIS_MESSAGING_WEBHOOK_SECRET=
JARVIS_MESSAGING_WEBHOOK_REPLY_URL=

# Public HTTPS origin used when validating Twilio signatures
JARVIS_PUBLIC_BASE_URL=
```

Protect the file:

```bash
chmod 600 .env
```

Then restart the backend:

```bash
systemctl --user restart jarvis.service
```

## Webhook endpoints

Use a public HTTPS reverse proxy/tunnel that forwards to the local JARVIS backend
on port 8787. Do not expose port 8787 directly to the public internet.

- Meta GET verification and POST callbacks:
  `/messaging/webhooks/whatsapp`, `/messaging/webhooks/instagram`,
  `/messaging/webhooks/messenger`
- Telegram: `/messaging/webhooks/telegram` with the Telegram secret-token header
- Slack Events API: `/messaging/webhooks/slack`
- LINE: `/messaging/webhooks/line`
- Twilio SMS/WhatsApp: `/messaging/webhooks/twilio`
- Generic JSON relay: `/messaging/webhooks/webhook`

Each webhook validates the provider-specific HMAC/signature/secret before
accepting content. Set webhook subscriptions and permissions in the provider's
own developer console. Do not disable signature checks to make a webhook work.

The generic webhook expects a JSON body in this shape:

```json
{
  "message": {
    "id": "source-message-id",
    "conversation_id": "conversation-or-channel-id",
    "sender_id": "contact-id",
    "sender_name": "Contact name",
    "text": "The incoming message"
  }
}
```

Sign the exact raw JSON bytes with HMAC-SHA256 using
`JARVIS_MESSAGING_WEBHOOK_SECRET`, and send it in
`X-JARVIS-Signature: sha256=<hex digest>`. When JARVIS approves a reply, it
POSTs a signed JSON object to `JARVIS_MESSAGING_WEBHOOK_REPLY_URL` using the
same header. This is the extension point for n8n or another permitted relay.

## Personal profile, contact book and message commands

Save recipients in the dashboard under **Communication Hub → Save a contact**.
For personal WhatsApp, select `WhatsApp personal (opens a pre-filled chat)` and
save the person's display name plus a phone number in international format,
digits only (for example `919876543210`). Do not put a leading plus, spaces,
hyphens or brackets in the number.

You can then ask JARVIS naturally, for example:

```text
Open WhatsApp and message Mr Ram "OK, I will call you."
Message Asha "I am in class. I will reply after 3 PM."
```

JARVIS resolves the name against the local contact book, preserves the exact
quoted text and creates a pending outgoing draft. It does not use an unknown
contact or guess between duplicate matches. Review the recipient and exact text
in the floating widget, then choose **APPROVE & OPEN WHATSAPP**. The official
WhatsApp click-to-chat link opens the conversation with the text pre-filled;
you must still press **Send** in WhatsApp. This personal-account path is a
handoff, not an API send or proof of delivery. WhatsApp documents that click-to-
chat opens a chat and can pre-fill the message field: see
https://faq.whatsapp.com/5913398998672934/.

For an actual API send after JARVIS approval, use the separate **WhatsApp
Business Cloud API** connector and save the contact with provider `whatsapp`.
It requires a Meta Business portfolio, WhatsApp Business Account, registered
business phone number and access token. It is not a way to automate an ordinary
personal WhatsApp account. See Meta's
https://developers.facebook.com/documentation/business-messaging/whatsapp/overview.

For Telegram, Slack, Discord, LINE, Gmail or Outlook, save the person under the
matching provider and make sure the official bot/OAuth connector is configured.
A message command without an explicit app can resolve a unique saved contact
across providers; duplicates require you to disambiguate by channel.

Run the local setup wizard as an alternative way to add personal knowledge and
contact notes:

```bash
cd ~/Works/Darshan-JARVIS-2.0
.venv/bin/python scripts/configure_messaging_profile.py
```


```bash
cd ~/Works/Darshan-JARVIS-2.0
.venv/bin/python scripts/configure_messaging_profile.py
```

The wizard stores your owner profile and optional contact relationship notes in
the local SQLite database. It does not ask for passwords or API credentials.

The owner profile is separate from general web/research knowledge. Add only
facts JARVIS is allowed to use when speaking for you:

- Your preferred name and sign-off.
- Your writing style (short/long, formal/casual, preferred language).
- Explicitly known availability and commitments (keep them current).
- Topics JARVIS must not discuss or information it must never disclose.

Use the authenticated local API:

- `GET /messaging/profile`
- `PUT /messaging/profile` with `owner_name`, `profile_text`, `reply_style`
- `PUT /messaging/contacts` with `provider`, `remote_id`, `display_name`,
  `relationship`, and `notes`

Contact notes and owner memories should be factual and intentionally saved. Do
not store passwords, authentication codes, financial credentials or private
information about other people unless it is necessary and lawful.

## Review and approval API

All routes below require the local JARVIS bearer token:

- `GET /messaging/status` — connector readiness and pending draft count.
- `GET /messaging/inbox` — locally stored message history.
- `GET /messaging/drafts` — pending drafts requiring review.
- `POST /messaging/drafts/{draft_id}/edit` — save edited text; still not sent.
- `POST /messaging/drafts/{draft_id}/approve` — send the exact saved text.
- `POST /messaging/drafts/{draft_id}/reject` — reject without sending.
- `POST /messaging/sync/gmail` or `/messaging/sync/outlook` — manual email sync.

The floating widget polls the approval queue and shows the sender, original
message, suggested reply, confidence and any missing facts. A new message raises
a native desktop notification and restores the floating widget if it was hidden.
The owner can edit, approve & send, or reject from the widget. The full dashboard
also has a Communication Hub page with connector status, recent inbox, owner
profile editor, and the same approval queue. Message content is inserted as plain
text, not HTML.

## Provider-specific notes

- WhatsApp free-form service replies are subject to the customer's service
  window and template requirements. JARVIS does not bypass those rules.
- Instagram and Messenger are Page/Professional messaging products. A Meta app
  may need app review and advanced access before it can receive messages from
  users outside its developer/test roles.
- Discord bot access requires an application and bot installation. The Message
  Content privileged intent may need to be enabled. Ordinary user-account
  automation (self-bots) is not supported.
- Telegram Bot API is intentionally used here; user-account MTProto/TDLib login
  is not silently enabled.
- Gmail and Microsoft inbox sync polls unread inbox items and does not mark
  them read. Configure refresh-token credentials to avoid short-lived access
  token expiry.
- For WhatsApp/Meta, Telegram, Slack, LINE, and Twilio webhooks, the local
  JARVIS URL must be reachable by that provider over HTTPS. A localhost-only
  callback cannot receive provider webhooks without a secure tunnel/reverse
  proxy.
