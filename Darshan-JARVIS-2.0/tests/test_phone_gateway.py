import base64
import hashlib
import hmac
import unittest
from unittest.mock import patch

from app.services import phone_gateway


class PhoneGatewayTests(unittest.TestCase):
    def test_twilio_signature_matches_sorted_post_parameters(self):
        token = "test-auth-token"
        url = "https://example.com/phone/status"
        params = {"To": "+919999999999", "CallSid": "CA123", "CallStatus": "completed"}
        signed = url + "".join(f"{key}{params[key]}" for key in sorted(params))
        signature = base64.b64encode(
            hmac.new(token.encode(), signed.encode(), hashlib.sha1).digest()
        ).decode()
        with patch.object(phone_gateway, "TWILIO_AUTH_TOKEN", token):
            self.assertTrue(phone_gateway.verify_twilio_signature(url, params, signature))
            self.assertFalse(phone_gateway.verify_twilio_signature(url, params, "invalid"))

    def test_twiml_stream_uses_wss_and_parameter_not_query_string(self):
        with (
            patch.object(phone_gateway, "TWILIO_ACCOUNT_SID", "ACtest"),
            patch.object(phone_gateway, "TWILIO_AUTH_TOKEN", "test-token"),
            patch.object(phone_gateway, "TWILIO_FROM_NUMBER", "+919999999999"),
            patch.object(phone_gateway, "JARVIS_PUBLIC_BASE_URL", "https://jarvis.example.com"),
        ):
            response = phone_gateway.start_twiml('Please say "hello" & welcome')
        xml = response.body.decode("utf-8")
        self.assertIn('url="wss://jarvis.example.com/phone/media"', xml)
        self.assertIn('<Parameter name="opening"', xml)
        self.assertIn("&quot;hello&quot; &amp; welcome", xml)
        self.assertNotIn("/phone/media?", xml)


if __name__ == "__main__":
    unittest.main()
