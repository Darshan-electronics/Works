import io
import sys
import types
import unittest
import wave
from unittest.mock import MagicMock, patch

from app.adapters import stt_vosk, tts_piper


class VoskAdapterTests(unittest.TestCase):
    def test_transcription_rejects_too_short_recording(self):
        with self.assertRaisesRegex(ValueError, "too short"):
            stt_vosk.transcribe_pcm(b"\x00" * 100)

    def test_transcription_rejects_oversized_recording(self):
        with self.assertRaisesRegex(ValueError, "too long"):
            stt_vosk.transcribe_pcm(b"\x00" * (stt_vosk.MAX_PCM_BYTES + 2))

    def test_transcription_rejects_odd_pcm_length(self):
        with self.assertRaisesRegex(ValueError, "Invalid PCM"):
            stt_vosk.transcribe_pcm(b"\x00" * 4001)

    def test_wav_adapter_rejects_non_wav_bytes(self):
        with self.assertRaisesRegex(ValueError, "valid PCM WAV"):
            stt_vosk.transcribe_wav(b"not a wav file")

    def test_wav_adapter_rejects_unsupported_channel_layout(self):
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(2)
            wav_file.setsampwidth(2)
            wav_file.setframerate(16000)
            wav_file.writeframes(b"\x00" * 6400)
        with self.assertRaisesRegex(ValueError, "mono, 16-bit PCM at 16 kHz"):
            stt_vosk.transcribe_wav(buffer.getvalue())


    def test_wav_adapter_decodes_supported_pcm_and_returns_transcript(self):
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(16000)
            wav_file.writeframes(b"\\x00" * 6400)

        expected = {
            "text": "hello jarvis",
            "recognized": True,
            "engine": "Vosk offline",
            "language": "en-IN",
            "input_format": "pcm_s16le_16000_mono",
        }
        with patch.object(stt_vosk, "transcribe_pcm", return_value=expected) as transcribe:
            result = stt_vosk.transcribe_wav(buffer.getvalue())

        self.assertEqual(result["text"], "hello jarvis")
        self.assertEqual(result["input_format"], "wav_pcm_s16le_16000_mono")
        transcribe.assert_called_once_with(b"\\x00" * 6400)


class PiperAdapterTests(unittest.TestCase):
    def test_piper_synthesis_uses_cached_python_api_and_config(self):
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

        fake_module = types.ModuleType("piper_tts")
        fake_module.SynthesisConfig = FakeConfig
        with patch.object(tts_piper, "_load_piper_voice", return_value=fake_voice):
            with patch.dict(sys.modules, {"piper_tts": fake_module}):
                audio = tts_piper._synthesize_piper("Hello from JARVIS")

        self.assertTrue(audio.startswith(b"RIFF"))
        self.assertEqual(captured["text"], "Hello from JARVIS")
        self.assertAlmostEqual(captured["length_scale"], 1.07)
        fake_voice.synthesize_wav.assert_called_once()

    def test_piper_failure_uses_espeak_fallback(self):
        with patch.object(tts_piper, "_piper_is_ready", return_value=True):
            with patch.object(tts_piper.shutil, "which", return_value="/usr/bin/espeak-ng"):
                with patch.object(tts_piper, "_synthesize_piper", side_effect=RuntimeError("Piper broken")):
                    with patch.object(tts_piper, "_synthesize_espeak", return_value=b"RIFF" + b"\x00" * 40) as fallback:
                        audio = tts_piper.synthesize_wav("Fallback speech")
        self.assertTrue(audio.startswith(b"RIFF"))
        fallback.assert_called_once_with("Fallback speech", "/usr/bin/espeak-ng")

    def test_synthesis_rejects_empty_text(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            tts_piper.synthesize_wav("  ")


if __name__ == "__main__":
    unittest.main()
