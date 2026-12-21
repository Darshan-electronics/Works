"""Validation helpers for images submitted to JARVIS vision chat."""
from __future__ import annotations

import base64
import binascii
from typing import Any

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGES = 4
MAX_TOTAL_IMAGE_BYTES = 12 * 1024 * 1024
ALLOWED_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}


def validate_image_attachments(items: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Validate bounded base64 images and verify their declared media type."""
    if not isinstance(items, list):
        raise ValueError("Images must be supplied as a list.")
    if len(items) > MAX_IMAGES:
        raise ValueError(f"Attach no more than {MAX_IMAGES} images at once.")

    validated: list[dict[str, str]] = []
    total_bytes = 0
    signatures = {
        "image/png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
        "image/webp": lambda data: len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP",
    }

    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Image {index} has an invalid payload.")
        mime_type = item.get("mime_type")
        encoded = item.get("data_base64")
        if mime_type not in ALLOWED_MIME_TYPES:
            raise ValueError(f"Image {index} must be PNG, JPEG or WebP.")
        if not isinstance(encoded, str) or not encoded:
            raise ValueError(f"Image {index} has no image data.")
        if len(encoded) > ((MAX_IMAGE_BYTES + 2) // 3) * 4 + 8:
            raise ValueError(f"Image {index} exceeds the 5 MiB size limit.")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"Image {index} is not valid base64 data.") from exc
        if not data or len(data) > MAX_IMAGE_BYTES:
            raise ValueError(f"Image {index} is empty or exceeds the 5 MiB size limit.")
        total_bytes += len(data)
        if total_bytes > MAX_TOTAL_IMAGE_BYTES:
            raise ValueError("The combined image size exceeds 12 MiB.")
        if not signatures[mime_type](data):
            raise ValueError(f"Image {index} content does not match its declared {mime_type} type.")
        validated.append({"mime_type": mime_type, "data_base64": encoded})

    return validated
