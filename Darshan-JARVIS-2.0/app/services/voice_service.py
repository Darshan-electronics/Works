"""Offline speech services for DARSHAN JARVIS.

Speech input uses Vosk with a local model. Speech output uses eSpeak NG and
returns WAV bytes to the desktop renderer; no cloud account is required.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = PROJECT_ROOT / "models" / "vosk-model-small-en-in-0.4"
MODEL_PATH = Path(os.getenv("VOSK_MODEL_PATH", str(DEFAULT_MODEL))).expanduser()
SAMPLE_RATE = 16000
MAX_PCM_BYTES = 4 * 1024 * 1024

_model = None
_model_lock = threading.Lock()
_transcribe_lock = threading.Lock()


class VoiceUnavailableError(RuntimeError):
    pass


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
                f"Vosk could not be imported in the JARVIS Python environment: {type(exc).__name__}: {str(exc)[:250]}. "
                "Run: bash scripts/setup_voice.sh"
            ) from exc
        missing = [
            path for path in (
                MODEL_PATH / "am" / "final.mdl",
                MODEL_PATH / "conf" / "model.conf",
            )
            if not path.is_file()
        ]
        if missing:
            raise VoiceUnavailableError(
                "Vosk model is incomplete. Missing: " + ", ".join(str(path) for path in missing)
            )
        SetLogLevel(-1)
        try:
            _model = Model(str(MODEL_PATH))
        except Exception as exc:
            raise VoiceUnavailableError(
                f"Could not load Vosk model at {MODEL_PATH}: {type(exc).__name__}: {str(exc)[:300]}"
            ) from exc
        return _model


def status() -> dict:
    """Report specific speech prerequisites instead of a vague unavailable flag."""
    try:
        import vosk  # noqa: F401
        vosk_installed = True
        vosk_error = ""
    except Exception as exc:
        vosk_installed = False
        vosk_error = f"Vosk import failed: {type(exc).__name__}: {str(exc)[:250]}"

    required_model_files = (
        MODEL_PATH / "am" / "final.mdl",
        MODEL_PATH / "conf" / "model.conf",
    )
    missing_model_files = [str(path) for path in required_model_files if not path.is_file()]
    model_ready = MODEL_PATH.is_dir() and not missing_model_files
    stt_ready = vosk_installed and model_ready

    tts_binary = shutil.which("espeak-ng") or shutil.which("espeak")
    input_error = ""
    if not vosk_installed:
        input_error = vosk_error or "Vosk is not installed in the JARVIS virtual environment."
    elif not MODEL_PATH.is_dir():
        input_error = f"Speech model folder is missing: {MODEL_PATH}"
    elif missing_model_files:
        input_error = "Speech model is incomplete; missing: " + ", ".join(missing_model_files)

    output_error = "" if tts_binary else "Neither espeak-ng nor espeak is installed or visible in the JARVIS service PATH."
    ready = stt_ready and bool(tts_binary)
    return {
        "speech_input_ready": stt_ready,
        "speech_input_engine": "Vosk offline" if stt_ready else "Unavailable",
        "speech_input_language": "English (India)",
        "speech_input_model_path": str(MODEL_PATH),
        "speech_input_error": input_error,
        "speech_output_ready": bool(tts_binary),
        "speech_output_engine": "eSpeak NG" if tts_binary and Path(tts_binary).name == "espeak-ng" else ("eSpeak" if tts_binary else "Unavailable"),
        "speech_output_binary": tts_binary or "",
        "speech_output_error": output_error,
        "message": "Voice input and output are ready." if ready else "; ".join(part for part in (input_error, output_error) if part),
    }


def transcribe_pcm(pcm: bytes) -> dict:
    if not isinstance(pcm, (bytes, bytearray)):
        raise ValueError("Audio payload must be raw PCM bytes.")
    if len(pcm) < 3200:
        raise ValueError("Recording is too short. Speak for at least 0.1 seconds.")
    if len(pcm) > MAX_PCM_BYTES:
        raise ValueError("Recording is too long. Maximum recording is about 60 seconds.")
    if len(pcm) % 2:
        raise ValueError("Invalid PCM audio length.")

    model = _load_model()
    try:
        from vosk import KaldiRecognizer
    except ImportError as exc:
        raise VoiceUnavailableError("Vosk is not installed. Run bash scripts/setup_voice.sh") from exc

    # The browser converts microphone samples to mono, signed 16-bit, 16 kHz PCM.
    # Serialize recognizer construction/use while sharing one loaded language model.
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
    }


def synthesize_wav(text: str) -> bytes:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Text to speak is empty.")
    text = text.strip()
    if len(text) > 4000:
        raise ValueError("Speech text exceeds the 4,000-character limit.")

    executable = shutil.which("espeak-ng") or shutil.which("espeak")
    if not executable:
        raise VoiceUnavailableError(
            "eSpeak NG is not installed. Run: bash scripts/setup_voice.sh"
        )

    voice = os.getenv("JARVIS_TTS_VOICE", "en")
    try:
        speed = int(os.getenv("JARVIS_TTS_SPEED", "165"))
    except ValueError as exc:
        raise RuntimeError("JARVIS_TTS_SPEED must be a number.") from exc
    speed = max(110, min(220, speed))

    try:
        completed = subprocess.run(
            [executable, "-v", voice, "-s", str(speed), "--stdout", text],
            capture_output=True,
            timeout=35,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Speech synthesis timed out.") from exc
    if completed.returncode != 0 or not completed.stdout.startswith(b"RIFF"):
        detail = completed.stderr.decode("utf-8", errors="replace")[-500:]
        raise RuntimeError("Speech synthesis failed: " + (detail or "No WAV audio was produced."))
    return completed.stdout
