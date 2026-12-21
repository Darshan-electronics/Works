"""Vosk offline speech-to-text adapter.

The adapter owns model loading, PCM validation and WAV decoding. It deliberately
accepts a small, documented audio contract: mono, 16 kHz, signed 16-bit PCM WAV.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import threading
import wave
from pathlib import Path

from .voice_errors import VoiceUnavailableError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = PROJECT_ROOT / "models" / "vosk-model-small-en-in-0.4"
MODEL_PATH = Path(os.getenv("VOSK_MODEL_PATH", str(DEFAULT_MODEL))).expanduser()
SAMPLE_RATE = 16000
MAX_PCM_BYTES = 4 * 1024 * 1024
MAX_WAV_BYTES = MAX_PCM_BYTES + 128 * 1024

_model = None
_model_lock = threading.Lock()
_transcribe_lock = threading.Lock()


def _vosk_available() -> bool:
    try:
        return importlib.util.find_spec("vosk") is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def _model_files() -> list[Path]:
    return [
        MODEL_PATH / "am" / "final.mdl",
        MODEL_PATH / "conf" / "model.conf",
    ]


def status() -> dict:
    """Return STT readiness independently of the TTS adapter."""
    installed = _vosk_available()
    missing = [str(path) for path in _model_files() if not path.is_file()]
    ready = installed and MODEL_PATH.is_dir() and not missing
    if not installed:
        error = "Vosk is not installed in the JARVIS Python environment."
    elif not MODEL_PATH.is_dir():
        error = f"Speech model folder is missing: {MODEL_PATH}"
    elif missing:
        error = "Speech model is incomplete; missing: " + ", ".join(missing)
    else:
        error = ""
    return {
        "speech_input_ready": ready,
        "speech_input_status": "ready" if ready else "unavailable",
        "speech_input_engine": "Vosk offline" if ready else "Unavailable",
        "speech_input_language": "English (India)",
        "speech_input_sample_rate": SAMPLE_RATE,
        "speech_input_model_path": str(MODEL_PATH),
        "speech_input_error": error,
    }


def _load_model():
    global _model
    if _model is not None:
        return _model
    with _model_lock:
        if _model is not None:
            return _model
        if not MODEL_PATH.is_dir():
            raise VoiceUnavailableError(
                "Offline speech model is missing. Run: bash scripts/setup_voice.sh"
            )
        try:
            from vosk import Model, SetLogLevel
        except Exception as exc:
            raise VoiceUnavailableError(
                "Vosk could not be imported in the JARVIS Python environment: "
                f"{type(exc).__name__}: {str(exc)[:250]}. "
                "Run: bash scripts/setup_voice.sh"
            ) from exc
        missing = [path for path in _model_files() if not path.is_file()]
        if missing:
            raise VoiceUnavailableError(
                "Vosk model is incomplete. Missing: "
                + ", ".join(str(path) for path in missing)
            )
        SetLogLevel(-1)
        try:
            _model = Model(str(MODEL_PATH))
        except Exception as exc:
            raise VoiceUnavailableError(
                f"Could not load Vosk model at {MODEL_PATH}: "
                f"{type(exc).__name__}: {str(exc)[:300]}"
            ) from exc
        return _model


def transcribe_pcm(pcm: bytes) -> dict:
    """Transcribe raw mono signed 16-bit little-endian PCM at 16 kHz."""
    if not isinstance(pcm, (bytes, bytearray)):
        raise ValueError("Audio payload must be raw PCM bytes.")
    if len(pcm) < 3200:
        raise ValueError("Recording is too short. Speak for at least 0.1 seconds.")
    if len(pcm) > MAX_PCM_BYTES:
        raise ValueError("Recording is too long. Maximum raw audio payload is 4 MiB.")
    if len(pcm) % 2:
        raise ValueError("Invalid PCM audio length.")
    model = _load_model()
    try:
        from vosk import KaldiRecognizer
    except ImportError as exc:
        raise VoiceUnavailableError(
            "Vosk is not installed. Run bash scripts/setup_voice.sh"
        ) from exc
    with _transcribe_lock:
        recognizer = KaldiRecognizer(model, SAMPLE_RATE)
        recognizer.SetWords(False)
        recognizer.AcceptWaveform(bytes(pcm))
        try:
            result = json.loads(recognizer.FinalResult())
        except json.JSONDecodeError as exc:
            raise RuntimeError("Speech recognition returned an invalid result.") from exc
    text = str(result.get("text", "")).strip()
    return {
        "text": text,
        "recognized": bool(text),
        "engine": "Vosk offline",
        "language": "en-IN",
        "input_format": "pcm_s16le_16000_mono",
    }


def transcribe_wav(audio: bytes) -> dict:
    """Decode a bounded PCM WAV file and pass it to the Vosk adapter."""
    if not isinstance(audio, (bytes, bytearray)) or not audio:
        raise ValueError("Audio file is empty.")
    if len(audio) > MAX_WAV_BYTES:
        raise ValueError("Audio file exceeds the 4 MiB audio limit.")
    try:
        with wave.open(io.BytesIO(bytes(audio)), "rb") as source:
            channels = source.getnchannels()
            sample_width = source.getsampwidth()
            sample_rate = source.getframerate()
            compression = source.getcomptype()
            frames = source.readframes(source.getnframes())
    except (wave.Error, EOFError, OSError) as exc:
        raise ValueError("Audio file is not a valid PCM WAV file.") from exc

    if compression != "NONE":
        raise ValueError("WAV audio must use uncompressed PCM encoding.")
    if channels != 1 or sample_width != 2 or sample_rate != SAMPLE_RATE:
        raise ValueError(
            "WAV format must be mono, 16-bit PCM at 16 kHz. "
            "Convert the file to that format and try again."
        )
    result = transcribe_pcm(frames)
    result["input_format"] = "wav_pcm_s16le_16000_mono"
    return result
