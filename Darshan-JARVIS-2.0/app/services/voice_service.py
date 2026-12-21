"""Application-level speech pipeline facade.

Speech engines live in independent provider adapters. Existing FastAPI routes
continue importing this module, keeping the public service API stable.
"""
from __future__ import annotations

from ..adapters import stt_vosk, tts_piper
from ..adapters.voice_errors import VoiceUnavailableError

# Public compatibility constants retained for diagnostics and external callers.
MODEL_PATH = stt_vosk.MODEL_PATH
SAMPLE_RATE = stt_vosk.SAMPLE_RATE
MAX_PCM_BYTES = stt_vosk.MAX_PCM_BYTES
PIPER_DATA_DIR = tts_piper.PIPER_DATA_DIR
PIPER_VOICE = tts_piper.PIPER_VOICE


def status() -> dict:
    """Report speech input and output independently, plus overall pipeline health."""
    input_status = stt_vosk.status()
    output_status = tts_piper.status()
    ready = bool(
        input_status.get("speech_input_ready")
        and output_status.get("speech_output_ready")
    )
    result = {**input_status, **output_status}
    result["voice_pipeline_ready"] = ready
    result["message"] = (
        "Offline voice input and output are ready."
        if ready
        else "; ".join(
            item for item in (
                input_status.get("speech_input_error", ""),
                output_status.get("speech_output_error", ""),
            ) if item
        )
    )
    return result


def transcribe_pcm(pcm: bytes) -> dict:
    """Transcribe live-microphone PCM through the Vosk adapter."""
    return stt_vosk.transcribe_pcm(pcm)


def transcribe_wav(audio: bytes) -> dict:
    """Transcribe an attached PCM WAV file through the Vosk adapter."""
    return stt_vosk.transcribe_wav(audio)


def synthesize_wav(text: str) -> bytes:
    """Generate offline speech through Piper, with eSpeak NG fallback."""
    return tts_piper.synthesize_wav(text)
