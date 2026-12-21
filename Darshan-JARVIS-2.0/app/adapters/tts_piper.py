"""Piper-first offline text-to-speech adapter with eSpeak NG fallback."""
from __future__ import annotations

import importlib.util
import io
import os
import re
import shutil
import subprocess
import threading
import wave
from pathlib import Path

from .voice_errors import VoiceUnavailableError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PIPER_DATA_DIR = Path(
    os.getenv("JARVIS_PIPER_DATA_DIR", str(PROJECT_ROOT / "models" / "piper"))
).expanduser()
PIPER_VOICE = os.getenv("JARVIS_PIPER_VOICE", "en_GB-alan-medium").strip()
_piper_voice = None
_piper_voice_lock = threading.Lock()
_synthesis_lock = threading.Lock()


def _piper_module_available() -> bool:
    try:
        return importlib.util.find_spec("piper_tts") is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def _piper_voice_files() -> tuple[Path, Path]:
    model = PIPER_DATA_DIR / f"{PIPER_VOICE}.onnx"
    return model, Path(str(model) + ".json")


def _piper_is_ready() -> bool:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", PIPER_VOICE) or ".." in PIPER_VOICE:
        return False
    model, config = _piper_voice_files()
    return _piper_module_available() and model.is_file() and config.is_file()


def status() -> dict:
    """Return TTS readiness independently of the STT adapter."""
    piper_ready = _piper_is_ready()
    espeak_binary = shutil.which("espeak-ng") or shutil.which("espeak")
    if piper_ready:
        engine, error = "Piper (offline)", ""
    elif espeak_binary:
        engine, error = "eSpeak NG fallback (offline)", ""
    else:
        model, config = _piper_voice_files()
        engine = "Unavailable"
        error = (
            f"Piper is not ready: install piper-tts and ensure {model.name} and "
            f"{config.name} exist in {PIPER_DATA_DIR}; eSpeak fallback is also unavailable."
        )
    ready = piper_ready or bool(espeak_binary)
    return {
        "speech_output_ready": ready,
        "speech_output_status": "ready" if ready else "unavailable",
        "speech_output_engine": engine,
        "speech_output_voice": PIPER_VOICE if piper_ready else "",
        "speech_output_model_dir": str(PIPER_DATA_DIR),
        "speech_output_binary": espeak_binary or "",
        "speech_output_error": error,
    }


def _load_piper_voice():
    global _piper_voice
    if _piper_voice is not None:
        return _piper_voice
    with _piper_voice_lock:
        if _piper_voice is not None:
            return _piper_voice
        if not _piper_is_ready():
            raise VoiceUnavailableError(
                f"Piper voice {PIPER_VOICE} is not installed in {PIPER_DATA_DIR}. "
                "Run scripts/setup_voice.sh."
            )
        try:
            from piper_tts import PiperVoice
        except Exception as exc:
            raise VoiceUnavailableError(
                f"Piper could not be imported: {type(exc).__name__}: {str(exc)[:250]}"
            ) from exc
        model_path, _config_path = _piper_voice_files()
        try:
            _piper_voice = PiperVoice.load(str(model_path))
        except Exception as exc:
            raise VoiceUnavailableError(
                f"Could not load Piper voice {model_path.name}: "
                f"{type(exc).__name__}: {str(exc)[:250]}"
            ) from exc
        return _piper_voice


def _synthesize_piper(text: str) -> bytes:
    voice = _load_piper_voice()
    try:
        from piper_tts import SynthesisConfig
    except Exception as exc:
        raise VoiceUnavailableError(
            "Piper SynthesisConfig is unavailable. Update piper-tts."
        ) from exc
    config = SynthesisConfig(
        volume=1.0,
        length_scale=1.07,
        noise_scale=0.55,
        noise_w_scale=0.70,
        normalize_audio=True,
    )
    output = io.BytesIO()
    try:
        with wave.open(output, "wb") as wav_file:
            voice.synthesize_wav(text, wav_file, syn_config=config)
    except Exception as exc:
        raise RuntimeError(
            f"Piper synthesis failed: {type(exc).__name__}: {str(exc)[:250]}"
        ) from exc
    audio = output.getvalue()
    if not audio.startswith(b"RIFF") or len(audio) < 44:
        raise RuntimeError("Piper returned an invalid WAV audio file.")
    return audio


def _synthesize_espeak(text: str, executable: str) -> bytes:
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
        raise RuntimeError("eSpeak speech synthesis timed out.") from exc
    if completed.returncode != 0 or not completed.stdout.startswith(b"RIFF"):
        detail = completed.stderr.decode("utf-8", errors="replace")[-500:]
        raise RuntimeError(
            "eSpeak speech synthesis failed: "
            + (detail or "No WAV audio was produced.")
        )
    return completed.stdout


def synthesize_wav(text: str) -> bytes:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Text to speak is empty.")
    text = text.strip()
    if len(text) > 4000:
        raise ValueError("Speech text exceeds the 4,000-character limit.")
    espeak_binary = shutil.which("espeak-ng") or shutil.which("espeak")
    with _synthesis_lock:
        if _piper_is_ready():
            try:
                return _synthesize_piper(text)
            except Exception as exc:
                if not espeak_binary:
                    if isinstance(exc, VoiceUnavailableError):
                        raise
                    raise RuntimeError(
                        "Piper synthesis failed and no eSpeak fallback is installed: "
                        f"{type(exc).__name__}: {str(exc)[:300]}"
                    ) from exc
        if espeak_binary:
            return _synthesize_espeak(text, espeak_binary)
        raise VoiceUnavailableError(
            "No offline speech output is available. Run: bash scripts/setup_voice.sh"
        )
