import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app.services import voice_service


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

    def test_piper_synthesis_uses_cached_python_api_and_deliberate_config(self):
        from unittest.mock import MagicMock
        fake_voice = MagicMock()
        captured = {}
        def fake_synthesize(text, wav_file, syn_config):
            captured["text"] = text
            captured["length_scale"] = syn_config.length_scale
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(22050)
            wav_file.writeframes(b"\x00" * 256)
        fake_voice.synthesize_wav.side_effect = fake_synthesize
        class FakeConfig:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
        fake_module = type("PiperModule", (), {"SynthesisConfig": FakeConfig})()
        with patch.object(voice_service, "_load_piper_voice", return_value=fake_voice):
            with patch.dict("sys.modules", {"piper_tts": fake_module}):
                audio = voice_service._synthesize_piper("Hello from JARVIS")
        self.assertTrue(audio.startswith(b"RIFF"))
        self.assertEqual(captured["text"], "Hello from JARVIS")
        self.assertAlmostEqual(captured["length_scale"], 1.07)
        fake_voice.synthesize_wav.assert_called_once()

    def test_piper_failure_uses_espeak_fallback(self):
        with patch.object(voice_service, "_piper_is_ready", return_value=True):
            with patch.object(voice_service.shutil, "which", return_value="/usr/bin/espeak-ng"):
                with patch.object(voice_service, "_synthesize_piper", side_effect=RuntimeError("Piper broken")):
                    with patch.object(voice_service, "_synthesize_espeak", return_value=b"RIFF" + b"\x00" * 40) as fallback:
                        audio = voice_service.synthesize_wav("Fallback speech")
        self.assertTrue(audio.startswith(b"RIFF"))
        fallback.assert_called_once_with("Fallback speech", "/usr/bin/espeak-ng")

    def test_synthesis_rejects_empty_text(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            voice_service.synthesize_wav("  ")

    def test_status_prefers_installed_piper_voice(self):
        import sys
        import types
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            voice = "en_GB-alan-medium"
            (data_dir / f"{voice}.onnx").write_bytes(b"model")
            (data_dir / f"{voice}.onnx.json").write_text("{}", encoding="utf-8")
            with patch.object(voice_service, "PIPER_DATA_DIR", data_dir), \
                 patch.object(voice_service, "PIPER_VOICE", voice), \
                 patch.object(voice_service, "_piper_module_available", return_value=True), \
                 patch.dict(sys.modules, {"vosk": types.ModuleType("vosk")}), \
                 patch.object(voice_service.shutil, "which", return_value=None):
                result = voice_service.status()
        self.assertTrue(result["speech_output_ready"])
        self.assertEqual(result["speech_output_engine"], "Piper (offline)")
        self.assertEqual(result["speech_output_voice"], "en_GB-alan-medium")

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
