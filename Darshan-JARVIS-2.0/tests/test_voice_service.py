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

    def test_status_reports_incomplete_vosk_model_folder(self):
        import sys
        import tempfile
        import types
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp:
            model = Path(temp)
            (model / "am").mkdir()
            (model / "am" / "final.mdl").write_bytes(b"test")
            with patch.object(voice_service, "MODEL_PATH", model):
                with patch.dict(sys.modules, {"vosk": types.ModuleType("vosk")}):
                    with patch.object(voice_service.shutil, "which", return_value=None):
                        result = voice_service.status()
        self.assertFalse(result["speech_input_ready"])
        self.assertIn("incomplete", result["speech_input_error"])
        self.assertFalse(result["speech_output_ready"])
        self.assertIn("espeak-ng", result["speech_output_error"])

    def test_status_reports_missing_vosk_package(self):
        import builtins
        import tempfile
        from pathlib import Path

        original_import = builtins.__import__
        def import_without_vosk(name, *args, **kwargs):
            if name == "vosk":
                raise ImportError("test Vosk import failure")
            return original_import(name, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temp:
            with patch.object(voice_service, "MODEL_PATH", Path(temp)):
                with patch("builtins.__import__", side_effect=import_without_vosk):
                    with patch.object(voice_service.shutil, "which", return_value=None):
                        result = voice_service.status()
        self.assertFalse(result["speech_input_ready"])
        self.assertIn("Vosk import failed", result["speech_input_error"])


if __name__ == "__main__":
    unittest.main()
