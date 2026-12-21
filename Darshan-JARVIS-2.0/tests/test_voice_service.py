import unittest
from unittest.mock import patch

from app.adapters import stt_vosk, tts_piper
from app.services import voice_service


class OfflineVoiceServiceTests(unittest.TestCase):
    def test_voice_service_composes_independent_engine_health(self):
        with patch.object(stt_vosk, "status", return_value={
            "speech_input_ready": True,
            "speech_input_status": "ready",
            "speech_input_error": "",
        }), patch.object(tts_piper, "status", return_value={
            "speech_output_ready": False,
            "speech_output_status": "unavailable",
            "speech_output_error": "No offline output engine.",
        }):
            result = voice_service.status()

        self.assertTrue(result["speech_input_ready"])
        self.assertFalse(result["speech_output_ready"])
        self.assertFalse(result["voice_pipeline_ready"])
        self.assertIn("No offline output engine", result["message"])

    def test_voice_service_delegates_live_pcm_to_stt_adapter(self):
        with patch.object(stt_vosk, "transcribe_pcm", return_value={"text": "hello"}) as transcribe:
            result = voice_service.transcribe_pcm(b"audio")
        self.assertEqual(result["text"], "hello")
        transcribe.assert_called_once_with(b"audio")

    def test_voice_service_delegates_wav_files_to_stt_adapter(self):
        with patch.object(stt_vosk, "transcribe_wav", return_value={"text": "meeting notes"}) as transcribe:
            result = voice_service.transcribe_wav(b"wav")
        self.assertEqual(result["text"], "meeting notes")
        transcribe.assert_called_once_with(b"wav")

    def test_voice_service_delegates_synthesis_to_tts_adapter(self):
        with patch.object(tts_piper, "synthesize_wav", return_value=b"RIFFaudio") as synthesize:
            result = voice_service.synthesize_wav("Hello")
        self.assertEqual(result, b"RIFFaudio")
        synthesize.assert_called_once_with("Hello")


if __name__ == "__main__":
    unittest.main()
