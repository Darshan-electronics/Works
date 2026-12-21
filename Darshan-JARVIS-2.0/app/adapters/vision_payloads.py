"""Provider-specific image message conversion helpers."""
from __future__ import annotations

from typing import Any


def to_ollama_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert JARVIS image objects to Ollama images: [base64, ...] format."""
    output: list[dict[str, Any]] = []
    for message in messages:
        item = {key: value for key, value in message.items() if key != "images"}
        images = message.get("images") or []
        if images:
            item["images"] = [
                image["data_base64"] if isinstance(image, dict) else image
                for image in images
            ]
        output.append(item)
    return output


def to_openai_compatible_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert image attachments to OpenAI-compatible data-URL content blocks."""
    output: list[dict[str, Any]] = []
    for message in messages:
        images = message.get("images") or []
        item = {key: value for key, value in message.items() if key != "images"}
        if images:
            parts: list[dict[str, Any]] = [
                {"type": "text", "text": str(message.get("content", ""))}
            ]
            for image in images:
                mime_type = image.get("mime_type", "image/png")
                data = image.get("data_base64", "")
                parts.append({
                    "type": "image_url",
                    "image_url": {
                        "url": "data:" + mime_type + ";base64," + data,
                        "detail": "auto",
                    },
                })
            item["content"] = parts
        output.append(item)
    return output
