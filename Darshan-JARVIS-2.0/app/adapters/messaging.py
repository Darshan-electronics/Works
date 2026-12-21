"""Official-provider messaging adapters for the JARVIS communication hub.

Only documented bot, business, page, delegated-mail or user-configured webhook
interfaces are used. Personal-account scraping/self-bots are intentionally not
implemented. Secrets are read from the process environment and never returned
by status endpoints.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import time
import uuid
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any
from urllib.parse import quote

import httpx


GRAPH_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0")


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def connector_status() -> list[dict[str, Any]]:
    """Return capability/configuration metadata without exposing credentials."""
    providers = [
        ("whatsapp_personal", "WhatsApp personal chat handoff", True, "Uses official wa.me click-to-chat to open a pre-filled chat; you must press Send in WhatsApp"),
        ("whatsapp", "WhatsApp Business Cloud API", bool(_env("WHATSAPP_ACCESS_TOKEN") and _env("WHATSAPP_PHONE_NUMBER_ID")), "Business Platform sender; JARVIS can send after your approval when API credentials and recipient eligibility are valid"),
        ("instagram", "Instagram Messaging API", bool(_env("META_PAGE_ACCESS_TOKEN") and _env("META_PAGE_ID") and _env("META_APP_SECRET")), "Professional account and Meta app permissions/review required"),
        ("messenger", "Facebook Messenger Platform", bool(_env("META_PAGE_ACCESS_TOKEN") and _env("META_PAGE_ID") and _env("META_APP_SECRET")), "Facebook Page and Meta app permissions/review required"),
        ("telegram", "Telegram Bot API", bool(_env("TELEGRAM_BOT_TOKEN") and _env("TELEGRAM_WEBHOOK_SECRET")), "Bot can only see chats/messages sent to that bot"),
        ("slack", "Slack", bool(_env("SLACK_BOT_TOKEN") and _env("SLACK_SIGNING_SECRET")), "Workspace bot, event subscriptions and message scopes required"),
        ("discord", "Discord bot", bool(_env("DISCORD_BOT_TOKEN")), "Bot only; message content intent and guild/channel permissions may be required"),
        ("line", "LINE Messaging API", bool(_env("LINE_CHANNEL_ACCESS_TOKEN") and _env("LINE_CHANNEL_SECRET")), "LINE Official Account; users must interact/follow the account"),
        ("twilio_sms", "SMS via Twilio", bool(_env("TWILIO_ACCOUNT_SID") and _env("TWILIO_AUTH_TOKEN") and _env("TWILIO_FROM_NUMBER")), "A provisioned Twilio sender and public signed webhook are required"),
        ("twilio_whatsapp", "WhatsApp via Twilio", bool(_env("TWILIO_ACCOUNT_SID") and _env("TWILIO_AUTH_TOKEN") and _env("TWILIO_WHATSAPP_FROM")), "Twilio WhatsApp sender; WhatsApp policy and template rules apply"),
        ("matrix", "Matrix", bool(_env("MATRIX_HOMESERVER") and _env("MATRIX_ACCESS_TOKEN")), "Configured Matrix account access token"),
        ("gmail", "Gmail", bool(_env("GMAIL_ACCESS_TOKEN") or (_env("GMAIL_CLIENT_ID") and _env("GMAIL_CLIENT_SECRET") and _env("GMAIL_REFRESH_TOKEN"))), "Delegated OAuth with Gmail read/send scopes; mailbox sync polls unread mail"),
        ("outlook", "Outlook / Microsoft 365", bool(_env("MICROSOFT_ACCESS_TOKEN") or (_env("MICROSOFT_CLIENT_ID") and _env("MICROSOFT_CLIENT_SECRET") and _env("MICROSOFT_REFRESH_TOKEN"))), "Delegated Microsoft Graph Mail.Read and Mail.Send scopes"),
        ("webhook", "Generic signed webhook / n8n", bool(_env("JARVIS_MESSAGING_WEBHOOK_SECRET") and _env("JARVIS_MESSAGING_WEBHOOK_REPLY_URL")), "Any service that can post/receive the documented signed normalized webhook format"),
    ]
    return [
        {
            "id": provider,
            "name": name,
            "configured": configured,
            "mode": "manual_handoff" if provider == "whatsapp_personal" else ("connected" if configured else "not_configured"),
            "requirements": requirements,
        }
        for provider, name, configured, requirements in providers
    ]


def verify_meta_signature(raw_body: bytes, signature: str) -> bool:
    secret = _env("META_APP_SECRET")
    if not secret or not signature.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_telegram_secret(header_secret: str) -> bool:
    secret = _env("TELEGRAM_WEBHOOK_SECRET")
    return bool(secret and header_secret and hmac.compare_digest(secret, header_secret))


def verify_slack_signature(raw_body: bytes, timestamp: str, signature: str) -> bool:
    secret = _env("SLACK_SIGNING_SECRET")
    if not secret or not timestamp or not signature:
        return False
    try:
        request_time = int(timestamp)
    except ValueError:
        return False
    if abs(time.time() - request_time) > 60 * 5:
        return False
    base = b"v0:" + timestamp.encode() + b":" + raw_body
    digest = hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest("v0=" + digest, signature)


def verify_line_signature(raw_body: bytes, signature: str) -> bool:
    secret = _env("LINE_CHANNEL_SECRET")
    if not secret or not signature:
        return False
    digest = hmac.new(secret.encode(), raw_body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(), signature)


def verify_generic_signature(raw_body: bytes, signature: str) -> bool:
    secret = _env("JARVIS_MESSAGING_WEBHOOK_SECRET")
    if not secret or not signature:
        return False
    supplied = signature.removeprefix("sha256=")
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied)


def verify_twilio_signature(url: str, form: dict[str, str], signature: str) -> bool:
    token = _env("TWILIO_AUTH_TOKEN")
    if not token or not signature or not url:
        return False
    value = url
    for key in sorted(form):
        value += key + form[key]
    digest = hmac.new(token.encode(), value.encode(), hashlib.sha1).digest()
    expected = base64.b64encode(digest).decode()
    return hmac.compare_digest(expected, signature)


def normalize_webhook(provider: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert a provider webhook into normalized inbound text messages."""
    events: list[dict[str, Any]] = []

    if provider == "telegram":
        for key in ("message", "edited_message", "channel_post"):
            message = payload.get(key)
            if not isinstance(message, dict):
                continue
            sender = message.get("from") or {}
            chat = message.get("chat") or {}
            text = message.get("text") or message.get("caption") or ""
            if not text or sender.get("is_bot"):
                continue
            events.append({
                "provider_message_id": str(message.get("message_id", "")),
                "conversation_id": str(chat.get("id", "")),
                "contact_id": str(sender.get("id", chat.get("id", ""))),
                "contact_name": sender.get("first_name", "") + ((" " + sender.get("last_name", "")) if sender.get("last_name") else ""),
                "body": str(text)[:12000],
                "metadata": {"chat_type": chat.get("type", ""), "username": sender.get("username", "")},
            })
        return events

    if provider in {"instagram", "messenger"}:
        for entry in payload.get("entry", []) or []:
            for event in entry.get("messaging", []) or []:
                message = event.get("message") or {}
                sender = event.get("sender") or {}
                text = message.get("text") or ""
                if not text or message.get("is_echo") or not sender.get("id"):
                    continue
                events.append({
                    "provider_message_id": str(message.get("mid", event.get("timestamp", ""))),
                    "conversation_id": str(event.get("recipient", {}).get("id", entry.get("id", ""))) + ":" + str(sender["id"]),
                    "contact_id": str(sender["id"]),
                    "contact_name": str(sender["id"]),
                    "body": str(text)[:12000],
                    "metadata": {"platform": provider, "page_id": str(entry.get("id", ""))},
                })
        return events

    if provider == "whatsapp":
        for entry in payload.get("entry", []) or []:
            for change in entry.get("changes", []) or []:
                value = change.get("value") or {}
                contacts = {
                    str(item.get("wa_id", "")): (item.get("profile") or {}).get("name", "")
                    for item in (value.get("contacts") or [])
                }
                for message in value.get("messages", []) or []:
                    sender = str(message.get("from", ""))
                    body = (message.get("text") or {}).get("body") or ""
                    if not sender or not body:
                        continue
                    events.append({
                        "provider_message_id": str(message.get("id", "")),
                        "conversation_id": sender,
                        "contact_id": sender,
                        "contact_name": contacts.get(sender, sender),
                        "body": str(body)[:12000],
                        "metadata": {"platform": "whatsapp_business", "phone_number_id": str(value.get("metadata", {}).get("phone_number_id", "")), "message_type": message.get("type", "text")},
                    })
        return events

    if provider == "slack":
        if payload.get("type") != "event_callback":
            return []
        event = payload.get("event") or {}
        if event.get("type") != "message" or event.get("subtype") or event.get("bot_id"):
            return []
        text = event.get("text") or ""
        user = event.get("user") or ""
        channel = event.get("channel") or ""
        if not text or not user or not channel:
            return []
        events.append({
            "provider_message_id": str(event.get("ts", "")),
            "conversation_id": str(channel),
            "contact_id": str(user),
            "contact_name": str(user),
            "body": str(text)[:12000],
            "metadata": {"thread_ts": str(event.get("thread_ts", "")), "team": str(payload.get("team_id", ""))},
        })
        return events

    if provider == "line":
        for event in payload.get("events", []) or []:
            if event.get("type") != "message":
                continue
            message = event.get("message") or {}
            source = event.get("source") or {}
            if message.get("type") != "text" or not message.get("text"):
                continue
            contact_id = str(source.get("userId") or source.get("groupId") or source.get("roomId") or "")
            if not contact_id:
                continue
            events.append({
                "provider_message_id": str(event.get("webhookEventId") or message.get("id", "")),
                "conversation_id": str(source.get("groupId") or source.get("roomId") or contact_id),
                "contact_id": contact_id,
                "contact_name": contact_id,
                "body": str(message["text"])[:12000],
                "metadata": {"reply_token": str(event.get("replyToken", "")), "source_type": source.get("type", "")},
            })
        return events

    if provider == "webhook":
        message = payload.get("message") if isinstance(payload.get("message"), dict) else payload
        if not isinstance(message, dict):
            return []
        body = message.get("text") or message.get("body") or ""
        contact_id = str(message.get("sender_id") or message.get("contact_id") or "")
        if body and contact_id:
            events.append({
                "provider_message_id": str(message.get("message_id") or message.get("id") or uuid.uuid4().hex),
                "conversation_id": str(message.get("conversation_id") or contact_id),
                "contact_id": contact_id,
                "contact_name": str(message.get("sender_name") or message.get("contact_name") or contact_id),
                "body": str(body)[:12000],
                "metadata": {"source": "signed_generic_webhook"},
            })
        return events

    return events


async def _post_json(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        response = await client.post(url, headers=headers, json=body)
        try:
            data = response.json()
        except ValueError:
            data = {"raw": response.text[:1000]}
        if response.is_error:
            raise RuntimeError(f"Messaging provider returned HTTP {response.status_code}: {json.dumps(data)[:1000]}")
        return data


async def _put_json(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        response = await client.put(url, headers=headers, json=body)
        try:
            data = response.json()
        except ValueError:
            data = {"raw": response.text[:1000]}
        if response.is_error:
            raise RuntimeError(f"Messaging provider returned HTTP {response.status_code}: {json.dumps(data)[:1000]}")
        return data


async def send_text(provider: str, recipient_id: str, text: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Send one approved text reply through a configured connector."""
    metadata = metadata or {}
    text = text.strip()
    if not text or len(text) > 12000:
        raise ValueError("Reply must contain 1–12,000 characters.")

    if provider == "telegram":
        token = _env("TELEGRAM_BOT_TOKEN")
        if not token:
            raise RuntimeError("Telegram Bot API is not configured.")
        return await _post_json(f"https://api.telegram.org/bot{token}/sendMessage", {}, {"chat_id": recipient_id, "text": text})

    if provider == "whatsapp_personal":
        phone = "".join(character for character in recipient_id if character.isdigit())
        if not (8 <= len(phone) <= 15) or phone.startswith("0"):
            raise ValueError("Personal WhatsApp needs a contact phone number in international format, digits only (for example 919876543210).")
        from urllib.parse import urlencode
        import webbrowser
        url = "https://wa.me/" + phone + "?" + urlencode({"text": text})
        opened = await asyncio.to_thread(webbrowser.open, url, 2, True)
        if not opened:
            raise RuntimeError("Could not open the WhatsApp chat in the default desktop browser.")
        return {
            "ok": True,
            "handed_off": True,
            "url": url,
            "message": "Opened the personal WhatsApp chat with the exact message pre-filled. Review it and press Send in WhatsApp. Personal WhatsApp does not expose an official API for JARVIS to press Send.",
        }

    if provider == "whatsapp":
        token, phone_id = _env("WHATSAPP_ACCESS_TOKEN"), _env("WHATSAPP_PHONE_NUMBER_ID")
        if not token or not phone_id:
            raise RuntimeError("WhatsApp Business Cloud API is not configured.")
        return await _post_json(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{phone_id}/messages",
            {"Authorization": f"Bearer {token}"},
            {"messaging_product": "whatsapp", "recipient_type": "individual", "to": recipient_id, "type": "text", "text": {"preview_url": False, "body": text}},
        )

    if provider in {"instagram", "messenger"}:
        token, page_id = _env("META_PAGE_ACCESS_TOKEN"), _env("META_PAGE_ID")
        if not token or not page_id:
            raise RuntimeError("Meta Page access token and Page ID are required.")
        return await _post_json(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/messages",
            {"Authorization": f"Bearer {token}"},
            {"recipient": {"id": recipient_id}, "messaging_type": "RESPONSE", "message": {"text": text}},
        )

    if provider == "slack":
        token = _env("SLACK_BOT_TOKEN")
        if not token:
            raise RuntimeError("Slack bot token is not configured.")
        body: dict[str, Any] = {"channel": recipient_id, "text": text}
        if metadata.get("thread_ts"):
            body["thread_ts"] = metadata["thread_ts"]
        return await _post_json("https://slack.com/api/chat.postMessage", {"Authorization": f"Bearer {token}"}, body)

    if provider == "discord":
        token = _env("DISCORD_BOT_TOKEN")
        if not token:
            raise RuntimeError("Discord bot token is not configured.")
        return await _post_json(
            f"https://discord.com/api/v10/channels/{recipient_id}/messages",
            {"Authorization": f"Bot {token}"},
            {"content": text, "allowed_mentions": {"parse": []}},
        )

    if provider == "line":
        token = _env("LINE_CHANNEL_ACCESS_TOKEN")
        if not token:
            raise RuntimeError("LINE Official Account channel token is not configured.")
        return await _post_json(
            "https://api.line.me/v2/bot/message/push",
            {"Authorization": f"Bearer {token}"},
            {"to": recipient_id, "messages": [{"type": "text", "text": text}]},
        )

    if provider == "twilio_sms" or provider == "twilio_whatsapp":
        sid, auth = _env("TWILIO_ACCOUNT_SID"), _env("TWILIO_AUTH_TOKEN")
        sender = _env("TWILIO_FROM_NUMBER") if provider == "twilio_sms" else _env("TWILIO_WHATSAPP_FROM")
        if not sid or not auth or not sender:
            raise RuntimeError("Twilio account, auth token and sender are required.")
        data = {"To": recipient_id, "From": sender, "Body": text}
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                data=data,
                auth=(sid, auth),
            )
            payload = response.json()
            if response.is_error:
                raise RuntimeError(f"Twilio returned HTTP {response.status_code}: {json.dumps(payload)[:1000]}")
            return payload

    if provider == "webhook":
        url = _env("JARVIS_MESSAGING_WEBHOOK_REPLY_URL")
        secret = _env("JARVIS_MESSAGING_WEBHOOK_SECRET")
        if not url or not secret:
            raise RuntimeError("Generic messaging reply URL and signing secret are not configured.")
        body = {
            "event": "approved_reply",
            "conversation_id": recipient_id,
            "text": text,
            "reply_to": str(metadata.get("provider_message_id", "")),
            "approved_by_owner": True,
            "sent_at": int(time.time()),
        }
        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        signature = hmac.new(secret.encode(), encoded, hashlib.sha256).hexdigest()
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.post(
                url,
                content=encoded,
                headers={"Content-Type": "application/json", "X-JARVIS-Signature": "sha256=" + signature},
            )
            response.raise_for_status()
            try:
                return response.json()
            except ValueError:
                return {"status_code": response.status_code, "text": response.text[:500]}

    if provider == "matrix":
        homeserver, token = _env("MATRIX_HOMESERVER").rstrip("/"), _env("MATRIX_ACCESS_TOKEN")
        if not homeserver or not token:
            raise RuntimeError("Matrix homeserver and access token are required.")
        txn = uuid.uuid4().hex
        return await _put_json(
            f"{homeserver}/_matrix/client/v3/rooms/{quote(recipient_id, safe='!:@')}/send/m.room.message/{txn}",
            {"Authorization": f"Bearer {token}"},
            {"msgtype": "m.text", "body": text},
        )

    if provider == "gmail":
        token = await _email_access_token("gmail")
        original_id = str(metadata.get("provider_message_id", ""))
        thread_id = str(metadata.get("thread_id", ""))
        subject = str(metadata.get("subject", ""))
        from email.utils import formataddr
        msg = EmailMessage()
        msg["To"] = recipient_id
        msg["Subject"] = subject if subject.lower().startswith("re:") else ("Re: " + subject if subject else "Reply from JARVIS")
        if metadata.get("message_id_header"):
            msg["In-Reply-To"] = str(metadata["message_id_header"])
            msg["References"] = str(metadata["message_id_header"])
        msg.set_content(text)
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode().rstrip("=")
        body = {"raw": raw}
        if thread_id:
            body["threadId"] = thread_id
        return await _post_json(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            {"Authorization": f"Bearer {token}"},
            body,
        )

    if provider == "outlook":
        token = await _email_access_token("outlook")
        original_id = str(metadata.get("provider_message_id", ""))
        if original_id:
            return await _post_json(
                f"https://graph.microsoft.com/v1.0/me/messages/{original_id}/reply",
                {"Authorization": f"Bearer {token}"},
                {"comment": text},
            )
        return await _post_json(
            "https://graph.microsoft.com/v1.0/me/sendMail",
            {"Authorization": f"Bearer {token}"},
            {"message": {"subject": metadata.get("subject", "Reply from JARVIS"), "body": {"contentType": "Text", "content": text}, "toRecipients": [{"emailAddress": {"address": recipient_id}}]}},
        )

    raise RuntimeError(f"Sending is not implemented for provider '{provider}'.")


_token_cache: dict[str, tuple[str, float]] = {}


async def _email_access_token(provider: str) -> str:
    """Use an access token or refresh it from an explicitly configured OAuth refresh token."""
    now = time.time()
    cached = _token_cache.get(provider)
    if cached and cached[1] > now + 60:
        return cached[0]

    if provider == "gmail":
        access = _env("GMAIL_ACCESS_TOKEN")
        client_id, client_secret, refresh = _env("GMAIL_CLIENT_ID"), _env("GMAIL_CLIENT_SECRET"), _env("GMAIL_REFRESH_TOKEN")
        token_url = "https://oauth2.googleapis.com/token"
        data = {"client_id": client_id, "client_secret": client_secret, "refresh_token": refresh, "grant_type": "refresh_token"}
    else:
        access = _env("MICROSOFT_ACCESS_TOKEN")
        client_id, client_secret, refresh = _env("MICROSOFT_CLIENT_ID"), _env("MICROSOFT_CLIENT_SECRET"), _env("MICROSOFT_REFRESH_TOKEN")
        tenant = _env("MICROSOFT_TENANT_ID") or "common"
        token_url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
        data = {"client_id": client_id, "client_secret": client_secret, "refresh_token": refresh, "grant_type": "refresh_token", "scope": "offline_access Mail.Read Mail.Send"}
    if refresh and client_id and client_secret:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            response = await client.post(token_url, data=data)
            result = response.json()
            if response.is_error or not result.get("access_token"):
                raise RuntimeError(f"{provider} OAuth refresh failed: {json.dumps(result)[:800]}")
            token = result["access_token"]
            _token_cache[provider] = (token, now + int(result.get("expires_in", 3600)))
            return token
    if access:
        return access
    raise RuntimeError(f"{provider} OAuth access/refresh token is not configured.")


def _decode_gmail_body(payload: dict[str, Any]) -> str:
    raw = payload.get("body", {}).get("data")
    if raw:
        try:
            return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "replace")
        except Exception:
            pass
    for part in payload.get("parts", []) or []:
        mime = str(part.get("mimeType", ""))
        if mime == "text/plain":
            result = _decode_gmail_body(part)
            if result:
                return result
        if part.get("parts"):
            result = _decode_gmail_body({"parts": part["parts"]})
            if result:
                return result
    return ""


async def poll_email(provider: str, limit: int = 15) -> list[dict[str, Any]]:
    """Fetch a bounded set of unread inbox messages for configured Gmail/Outlook accounts."""
    token = await _email_access_token(provider)
    messages: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        if provider == "gmail":
            response = await client.get(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                headers={"Authorization": f"Bearer {token}"},
                params={"q": "in:inbox is:unread newer_than:14d", "maxResults": max(1, min(limit, 30))},
            )
            response.raise_for_status()
            ids = response.json().get("messages", []) or []
            for item in ids:
                detail = await client.get(
                    f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{item['id']}",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"format": "full"},
                )
                detail.raise_for_status()
                data = detail.json()
                headers = {h["name"].lower(): h["value"] for h in data.get("payload", {}).get("headers", [])}
                sender_name, sender_email = parseaddr(headers.get("from", ""))
                body = _decode_gmail_body(data.get("payload", {})) or data.get("snippet", "")
                if sender_email and body:
                    messages.append({
                        "provider_message_id": str(data.get("id", "")),
                        "conversation_id": str(data.get("threadId", data.get("id", ""))),
                        "contact_id": sender_email,
                        "contact_name": sender_name or sender_email,
                        "body": (f"Subject: {headers.get('subject', '')}\n\n" + body)[:12000],
                        "metadata": {"thread_id": str(data.get("threadId", "")), "subject": headers.get("subject", ""), "from_address": sender_email, "message_id_header": headers.get("message-id", ""), "label_ids": data.get("labelIds", [])},
                    })
        elif provider == "outlook":
            response = await client.get(
                "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages",
                headers={"Authorization": f"Bearer {token}"},
                params={"$filter": "isRead eq false", "$top": max(1, min(limit, 30)), "$select": "id,conversationId,from,subject,bodyPreview,receivedDateTime"},
            )
            response.raise_for_status()
            for item in response.json().get("value", []) or []:
                from_obj = item.get("from", {}).get("emailAddress", {})
                sender = from_obj.get("address", "")
                body = item.get("bodyPreview", "")
                if sender and body:
                    messages.append({
                        "provider_message_id": str(item.get("id", "")),
                        "conversation_id": str(item.get("conversationId", item.get("id", ""))),
                        "contact_id": sender,
                        "contact_name": from_obj.get("name", sender),
                        "body": (f"Subject: {item.get('subject', '')}\n\n" + body)[:12000],
                        "metadata": {"subject": item.get("subject", ""), "from_address": sender},
                    })
    return messages



async def matrix_sync_loop(on_message):
    """Long-poll a Matrix account using the official Client-Server /sync endpoint."""
    homeserver = _env("MATRIX_HOMESERVER").rstrip("/")
    token = _env("MATRIX_ACCESS_TOKEN")
    if not homeserver or not token:
        return
    since = _env("MATRIX_SYNC_TOKEN") or None
    own_user = ""
    headers = {"Authorization": f"Bearer {token}"}
    while True:
        try:
            async with httpx.AsyncClient(timeout=45, follow_redirects=False) as client:
                if not own_user:
                    who = await client.get(homeserver + "/_matrix/client/v3/account/whoami", headers=headers)
                    who.raise_for_status()
                    own_user = str(who.json().get("user_id", ""))
                params: dict[str, Any] = {"timeout": 30000, "filter": json.dumps({"room": {"timeline": {"limit": 20}}})}
                if since:
                    params["since"] = since
                response = await client.get(homeserver + "/_matrix/client/v3/sync", headers=headers, params=params)
                response.raise_for_status()
                payload = response.json()
            next_batch = payload.get("next_batch")
            if next_batch:
                since = str(next_batch)
            joined = (payload.get("rooms") or {}).get("join") or {}
            for room_id, room_data in joined.items():
                timeline = (room_data.get("timeline") or {}).get("events") or []
                for event in timeline:
                    content = event.get("content") or {}
                    sender = str(event.get("sender", ""))
                    if event.get("type") != "m.room.message" or sender == own_user:
                        continue
                    if content.get("msgtype") not in {"m.text", "m.notice"}:
                        continue
                    body = str(content.get("body", "")).strip()
                    if not body:
                        continue
                    await on_message({
                        "provider_message_id": str(event.get("event_id", "")),
                        "conversation_id": str(room_id),
                        "contact_id": sender,
                        "contact_name": sender,
                        "body": body[:12000],
                        "metadata": {"room_id": room_id, "sender": sender},
                    })
        except Exception:
            await asyncio.sleep(5)


async def discord_gateway_loop(on_message):
    """Optional official Discord bot Gateway listener; self-bot/user-token login is unsupported."""
    token = _env("DISCORD_BOT_TOKEN")
    if not token:
        return
    import websockets
    intents = (1 << 0) | (1 << 9) | (1 << 12) | (1 << 15)
    while True:
        heartbeat_task = None
        try:
            async with websockets.connect(
                "wss://gateway.discord.gg/?v=10&encoding=json",
                ping_interval=None,
                open_timeout=20,
                close_timeout=5,
                max_size=2**20,
            ) as socket:
                sequence = None

                async def heartbeat_loop(interval: float):
                    while True:
                        await asyncio.sleep(interval)
                        await socket.send(json.dumps({"op": 1, "d": sequence}))

                async for raw in socket:
                    data = json.loads(raw)
                    op = data.get("op")
                    if data.get("s") is not None:
                        sequence = data["s"]
                    if op == 10:
                        interval = int(data["d"]["heartbeat_interval"]) / 1000
                        if heartbeat_task:
                            heartbeat_task.cancel()
                        heartbeat_task = asyncio.create_task(heartbeat_loop(interval))
                        await socket.send(json.dumps({
                            "op": 2,
                            "d": {
                                "token": token,
                                "intents": intents,
                                "properties": {"os": "linux", "browser": "jarvis", "device": "jarvis"},
                            },
                        }))
                    elif op == 1:
                        await socket.send(json.dumps({"op": 1, "d": sequence}))
                    elif op in {7, 9}:
                        break
                    elif op == 0 and data.get("t") == "MESSAGE_CREATE":
                        event = data.get("d") or {}
                        author = event.get("author") or {}
                        if author.get("bot") or not event.get("content") or not event.get("channel_id"):
                            continue
                        await on_message({
                            "provider_message_id": str(event.get("id", "")),
                            "conversation_id": str(event.get("channel_id", "")),
                            "contact_id": str(author.get("id", "")),
                            "contact_name": str(author.get("global_name") or author.get("username") or author.get("id", "")),
                            "body": str(event.get("content", ""))[:12000],
                            "metadata": {"guild_id": event.get("guild_id", ""), "channel_id": event.get("channel_id", "")},
                        })
        except Exception:
            await asyncio.sleep(10)
        finally:
            if heartbeat_task:
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except (asyncio.CancelledError, Exception):
                    pass


async def email_poll_loop(on_message):
    """Poll enabled email inboxes at a conservative interval without marking mail read."""
    while True:
        for provider in ("gmail", "outlook"):
            try:
                configured = any(x["id"] == provider and x["configured"] for x in connector_status())
                if configured:
                    messages = await poll_email(provider)
                    for message in messages:
                        await on_message(provider, message)
            except Exception:
                # The API status endpoint surfaces connector readiness; polling
                # failures are non-fatal and do not disclose message contents.
                pass
        await __import__("asyncio").sleep(max(30, int(_env("MESSAGING_EMAIL_POLL_SECONDS") or "90")))
