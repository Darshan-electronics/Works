import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app.services import voice_service


class FakeCompleted:
    returncode = 0
    stdout = b"RIFF" + b"\x00" * 40
    stderr = b""


class FakeFailedCompleted:
    returncode = 1
    stdout = b""
    stderr = b"Piper test failure"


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

    def test_piper_synthesis_uses_local_model_and_safe_arguments(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            voice = "en_US-lessac-medium"
            (data_dir / f"{voice}.onnx").write_bytes(b"model")
            (data_dir / f"{voice}.onnx.json").write_text("{}", encoding="utf-8")
            def fake_run(command, **kwargs):
                Path(command[command.index("-f") + 1]).write_bytes(b"RIFF" + b"\x00" * 40)
                return FakeCompleted()
            with patch.object(voice_service, "PIPER_DATA_DIR", data_dir), \
                 patch.object(voice_service, "PIPER_VOICE", voice), \
                 patch.object(voice_service, "_piper_module_available", return_value=True), \
                 patch.object(voice_service.subprocess, "run", side_effect=fake_run) as run:
                audio = voice_service.synthesize_wav("Hello from JARVIS")
        self.assertTrue(audio.startswith(b"RIFF"))
        command = run.call_args.args[0]
        self.assertEqual(command[1:3], ["-m", "piper_tts"])
        self.assertEqual(command[-2:], ["--", "Hello from JARVIS"])
        self.assertIs(run.call_args.kwargs["shell"], False)
        self.assertEqual(run.call_args.kwargs["timeout"], voice_service.PIPER_TIMEOUT_SECONDS)

    def test_piper_failure_uses_espeak_fallback(self):
        with patch.object(voice_service, "_piper_is_ready", return_value=True):
            with patch.object(voice_service.shutil, "which", return_value="/usr/bin/espeak-ng"):
                with patch.object(voice_service.subprocess, "run", side_effect=[FakeFailedCompleted(), FakeCompleted()]) as run:
                    audio = voice_service.synthesize_wav("Fallback speech")
        self.assertTrue(audio.startswith(b"RIFF"))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0][0], "/usr/bin/espeak-ng")
        self.assertIs(run.call_args.kwargs["shell"], False)

    def test_synthesis_rejects_empty_text(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            voice_service.synthesize_wav("  ")

    def test_status_prefers_installed_piper_voice(self):
        import sys
        import types
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            (data_dir / "en_US-lessac-medium.onnx").write_bytes(b"model")
            (data_dir / "en_US-lessac-medium.onnx.json").write_text("{}", encoding="utf-8")
            with patch.object(voice_service, "PIPER_DATA_DIR", data_dir), \
                 patch.object(voice_service, "_piper_module_available", return_value=True), \
                 patch.dict(sys.modules, {"vosk": types.ModuleType("vosk")}), \
                 patch.object(voice_service.shutil, "which", return_value=None):
                result = voice_service.status()
        self.assertTrue(result["speech_output_ready"])
        self.assertEqual(result["speech_output_engine"], "Piper (offline)")

    def test_status_reports_incomplete_vosk_model_folder(self):
        import sys
        import types
        with tempfile.TemporaryDirectory() as temporary:
            model = Path(temporary)
            (model / "am").mkdir()
            (model / "am" / "final.mdl").write_bytes(b"test")
            with patch.object(voice_service, "MODEL_PATH", model), \
                 patch.dict(sys.modules, {"vosk": types.ModuleType("vosk")}), \
                 patch.object(voice_service, "_piper_is_ready", return_value=False), \
                 patch.object(voice_service.shutil, "which", return_value=None):
                result = voice_service.status()
        self.assertFalse(result["speech_input_ready"])
        self.assertIn("incomplete", result["speech_input_error"])
        self.assertFalse(result["speech_output_ready"])
        self.assertIn("Piper is not ready", result["speech_output_error"])

    def test_status_reports_missing_vosk_package(self):
        import builtins
        original_import = builtins.__import__
        def import_without_vosk(name, *args, **kwargs):
            if name == "vosk":
                raise ImportError("test Vosk import failure")
            return original_import(name, *args, **kwargs)
        with patch("builtins.__import__", side_effect=import_without_vosk), \
             patch.object(voice_service, "_piper_is_ready", return_value=False), \
             patch.object(voice_service.shutil, "which", return_value=None):
            result = voice_service.status()
        self.assertFalse(result["speech_input_ready"])
        self.assertIn("Vosk import failed", result["speech_input_error"])


if __name__ == "__main__":
    unittest.main()
