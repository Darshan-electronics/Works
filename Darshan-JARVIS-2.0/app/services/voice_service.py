"""Offline Vosk recognition and Piper-first neural speech synthesis."""
from __future__ import annotations
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import threading
import wave
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = PROJECT_ROOT / "models" / "vosk-model-small-en-in-0.4"
MODEL_PATH = Path(os.getenv("VOSK_MODEL_PATH", str(DEFAULT_MODEL))).expanduser()
PIPER_DATA_DIR = Path(os.getenv("JARVIS_PIPER_DATA_DIR", str(PROJECT_ROOT / "models" / "piper"))).expanduser()
PIPER_VOICE = os.getenv("JARVIS_PIPER_VOICE", "en_GB-alan-medium").strip()
SAMPLE_RATE = 16000
MAX_PCM_BYTES = 4 * 1024 * 1024
PIPER_TIMEOUT_SECONDS = 75
_model = None
_piper_voice = None
_model_lock = threading.Lock()
_piper_voice_lock = threading.Lock()
_transcribe_lock = threading.Lock()
_synthesis_lock = threading.Lock()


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
            raise VoiceUnavailableError("Offline speech model is missing. Run: bash scripts/setup_voice.sh")
        try:
            from vosk import Model, SetLogLevel
        except Exception as exc:
            raise VoiceUnavailableError(
                f"Vosk could not be imported in the JARVIS Python environment: {type(exc).__name__}: {str(exc)[:250]}. "
                "Run: bash scripts/setup_voice.sh"
            ) from exc
        missing = [p for p in (MODEL_PATH / "am" / "final.mdl", MODEL_PATH / "conf" / "model.conf") if not p.is_file()]
        if missing:
            raise VoiceUnavailableError("Vosk model is incomplete. Missing: " + ", ".join(str(p) for p in missing))
        SetLogLevel(-1)
        try:
            _model = Model(str(MODEL_PATH))
        except Exception as exc:
            raise VoiceUnavailableError(
                f"Could not load Vosk model at {MODEL_PATH}: {type(exc).__name__}: {str(exc)[:300]}"
            ) from exc
        return _model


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
    """Report speech prerequisites and selected offline engines."""
    try:
        import vosk  # noqa: F401
        vosk_installed, vosk_error = True, ""
    except Exception as exc:
        vosk_installed = False
        vosk_error = f"Vosk import failed: {type(exc).__name__}: {str(exc)[:250]}"
    required = (MODEL_PATH / "am" / "final.mdl", MODEL_PATH / "conf" / "model.conf")
    missing = [str(p) for p in required if not p.is_file()]
    model_ready = MODEL_PATH.is_dir() and not missing
    stt_ready = vosk_installed and model_ready
    piper_ready = _piper_is_ready()
    espeak_binary = shutil.which("espeak-ng") or shutil.which("espeak")
    input_error = ""
    if not vosk_installed:
        input_error = vosk_error
    elif not MODEL_PATH.is_dir():
        input_error = f"Speech model folder is missing: {MODEL_PATH}"
    elif missing:
        input_error = "Speech model is incomplete; missing: " + ", ".join(missing)
    if piper_ready:
        output_engine, output_error = "Piper (offline)", ""
    elif espeak_binary:
        output_engine, output_error = "eSpeak NG fallback (offline)", ""
    else:
        model, config = _piper_voice_files()
        output_engine = "Unavailable"
        output_error = f"Piper is not ready: install piper-tts and ensure {model.name} and {config.name} exist in {PIPER_DATA_DIR}; eSpeak fallback is also unavailable."
    output_ready = piper_ready or bool(espeak_binary)
    ready = stt_ready and output_ready
    return {
        "speech_input_ready": stt_ready,
        "speech_input_engine": "Vosk offline" if stt_ready else "Unavailable",
        "speech_input_language": "English (India)",
        "speech_input_model_path": str(MODEL_PATH),
        "speech_input_error": input_error,
        "speech_output_ready": output_ready,
        "speech_output_engine": output_engine,
        "speech_output_voice": PIPER_VOICE if piper_ready else "",
        "speech_output_model_dir": str(PIPER_DATA_DIR),
        "speech_output_binary": espeak_binary or "",
        "speech_output_error": output_error,
        "message": "Offline voice input and output are ready." if ready else "; ".join(x for x in (input_error, output_error) if x),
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
    with _transcribe_lock:
        recognizer = KaldiRecognizer(model, SAMPLE_RATE)
        recognizer.SetWords(False)
        recognizer.AcceptWaveform(bytes(pcm))
        try:
            result = json.loads(recognizer.FinalResult())
        except json.JSONDecodeError as exc:
            raise RuntimeError("Speech recognition returned an invalid result.") from exc
    text = str(result.get("text", "")).strip()
    return {"text": text, "recognized": bool(text), "engine": "Vosk offline", "language": "en-IN"}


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
                f"Could not load Piper voice {model_path.name}: {type(exc).__name__}: {str(exc)[:250]}"
            ) from exc
        return _piper_voice


def _synthesize_piper(text: str) -> bytes:
    voice = _load_piper_voice()
    try:
        from piper_tts import SynthesisConfig
    except Exception as exc:
        raise VoiceUnavailableError("Piper SynthesisConfig is unavailable. Update piper-tts.") from exc

    # Deliberate British delivery: slightly slower pacing and restrained variation.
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
        raise RuntimeError(f"Piper synthesis failed: {type(exc).__name__}: {str(exc)[:250]}") from exc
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
            capture_output=True, timeout=35, check=False, shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("eSpeak speech synthesis timed out.") from exc
    if completed.returncode != 0 or not completed.stdout.startswith(b"RIFF"):
        detail = completed.stderr.decode("utf-8", errors="replace")[-500:]
        raise RuntimeError("eSpeak speech synthesis failed: " + (detail or "No WAV audio was produced."))
    return completed.stdout


def synthesize_wav(text: str) -> bytes:
    """Prefer the configured Piper voice; fall back to local eSpeak NG."""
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
                        f"Piper synthesis failed and no eSpeak fallback is installed: {type(exc).__name__}: {str(exc)[:300]}"
                    ) from exc
        if espeak_binary:
            return _synthesize_espeak(text, espeak_binary)
        raise VoiceUnavailableError("No offline speech output is available. Run: bash scripts/setup_voice.sh")
