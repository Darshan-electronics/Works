import base64
import unittest

from app.services.vision import (
    MAX_IMAGES,
    validate_image_attachments,
)


def attachment(mime_type, raw):
    return {
        "mime_type": mime_type,
        "data_base64": base64.b64encode(raw).decode("ascii"),
    }


class VisionValidationTests(unittest.TestCase):
    def test_accepts_png_jpeg_and_webp_signatures(self):
        items = [
            attachment("image/png", b"\x89PNG\r\n\x1a\ncontent"),
            attachment("image/jpeg", b"\xff\xd8\xffcontent"),
            attachment("image/webp", b"RIFF\x04\x00\x00\x00WEBPcontent"),
        ]
        result = validate_image_attachments(items)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[1]["mime_type"], "image/jpeg")

    def test_rejects_mime_type_that_does_not_match_file_signature(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_image_attachments([
                attachment("image/png", b"\xff\xd8\xffnot-png")
            ])

    def test_rejects_invalid_base64(self):
        with self.assertRaisesRegex(ValueError, "base64"):
            validate_image_attachments([{
                "mime_type": "image/png",
                "data_base64": "not base64!",
            }])

    def test_rejects_unsupported_media_type(self):
        with self.assertRaisesRegex(ValueError, "PNG, JPEG or WebP"):
            validate_image_attachments([{
                "mime_type": "image/gif",
                "data_base64": base64.b64encode(b"GIF89a").decode(),
            }])

    def test_rejects_more_than_four_images(self):
        item = attachment("image/png", b"\x89PNG\r\n\x1a\ncontent")
        with self.assertRaisesRegex(ValueError, "no more than"):
            validate_image_attachments([item] * (MAX_IMAGES + 1))

    def test_rejects_images_with_empty_or_oversized_data(self):
        with self.assertRaisesRegex(ValueError, "no image data"):
            validate_image_attachments([{
                "mime_type": "image/png",
                "data_base64": base64.b64encode(b"").decode(),
            }])
        huge = b"\x89PNG\r\n\x1a\n" + b"x" * (5 * 1024 * 1024)
        with self.assertRaisesRegex(ValueError, "5 MiB"):
            validate_image_attachments([attachment("image/png", huge)])


if __name__ == "__main__":
    unittest.main()
