import unittest
from unittest.mock import patch

from app.services import voice_service


class FakeCompleted:
    returncode = 0
    stdout = b"RIFF" + b"\x00" * 12
    stderr = b""


class OfflineVoiceServiceTests(unittest.TestCase):
    def test_transcription_rejects_too_short_recording(self):
        with self.assertRaisesRegex(ValueError, "too short"):
            voice_service.transcribe_pcm(b"\x00" * 100)

    def test_transcription_rejects_oversized_recording(self):
        with self.assertRaisesRegex(ValueError, "too long"):
            voice_service.transcribe_pcm(b"\x00" * (voice_service.MAX_PCM_BYTES + 2))

    def test_transcription_rejects_odd_pcm_length(self):
        with self.assertRaisesRegex(ValueError, "Invalid PCM"):
            voice_service.transcribe_pcm(b"\x00" * 4001)

    def test_synthesis_uses_fixed_argument_list_and_returns_wav(self):
        with patch.object(voice_service.shutil, "which", return_value="/usr/bin/espeak-ng"):
            with patch.object(voice_service.subprocess, "run", return_value=FakeCompleted()) as run:
                audio = voice_service.synthesize_wav("Hello from JARVIS")

        self.assertTrue(audio.startswith(b"RIFF"))
        args, kwargs = run.call_args
        self.assertEqual(args[0][0], "/usr/bin/espeak-ng")
        self.assertEqual(args[0][-1], "Hello from JARVIS")
        self.assertIs(kwargs["shell"], False)
        self.assertEqual(kwargs["timeout"], 35)

    def test_synthesis_rejects_empty_text(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            voice_service.synthesize_wav("  ")


if __name__ == "__main__":
    unittest.main()
