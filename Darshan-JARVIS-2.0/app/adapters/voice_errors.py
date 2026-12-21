"""Shared errors raised by local speech adapters."""


class VoiceUnavailableError(RuntimeError):
    """Raised when an optional offline speech engine is not configured."""
