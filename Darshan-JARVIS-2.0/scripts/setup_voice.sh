#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [[ $EUID -eq 0 ]]; then
  echo "Run this script as your normal signed-in desktop user, not with sudo." >&2
  exit 1
fi
PYTHON="$ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "JARVIS virtual environment not found. Run the JARVIS installer first." >&2
  exit 1
fi
VOSK_MODEL="vosk-model-small-en-in-0.4"
VOSK_MODEL_DIR="$ROOT/models/$VOSK_MODEL"
VOSK_MODEL_URL="https://alphacephei.com/vosk/models/$VOSK_MODEL.zip"
PIPER_VOICE="${JARVIS_PIPER_VOICE:-en_US-lessac-medium}"
PIPER_DATA_DIR="${JARVIS_PIPER_DATA_DIR:-$ROOT/models/piper}"

echo "=== DARSHAN JARVIS OFFLINE VOICE SETUP ==="
echo "[1/5] Installing Linux audio fallback and archive tools..."
if ! command -v espeak-ng >/dev/null 2>&1; then sudo dnf install -y espeak-ng; fi
if ! command -v unzip >/dev/null 2>&1; then sudo dnf install -y unzip; fi
if ! command -v curl >/dev/null 2>&1; then sudo dnf install -y curl; fi

echo "[2/5] Installing Vosk and Piper into the JARVIS virtual environment..."
"$PYTHON" -m pip install "vosk>=0.3.45" "piper-tts>=1.9.0"

echo "[3/5] Installing Indian-English offline recognition model..."
mkdir -p "$ROOT/models"
if [[ -f "$VOSK_MODEL_DIR/conf/model.conf" && -f "$VOSK_MODEL_DIR/am/final.mdl" ]]; then
  echo "Vosk model already exists: $VOSK_MODEL_DIR"
else
  TMP_DIR="$(mktemp -d)"
  trap 'rm -rf "$TMP_DIR"' EXIT
  curl --fail --location --retry 3 --output "$TMP_DIR/vosk-model.zip" "$VOSK_MODEL_URL"
  unzip -q "$TMP_DIR/vosk-model.zip" -d "$TMP_DIR/unpacked"
  if [[ ! -f "$TMP_DIR/unpacked/$VOSK_MODEL/conf/model.conf" || ! -f "$TMP_DIR/unpacked/$VOSK_MODEL/am/final.mdl" ]]; then
    echo "Downloaded Vosk archive did not contain the expected model." >&2
    exit 1
  fi
  rm -rf "$VOSK_MODEL_DIR"
  mv "$TMP_DIR/unpacked/$VOSK_MODEL" "$VOSK_MODEL_DIR"
  rm -rf "$TMP_DIR"
  trap - EXIT
fi

echo "[4/5] Installing the Piper voice model..."
mkdir -p "$PIPER_DATA_DIR"
if [[ ! -f "$PIPER_DATA_DIR/$PIPER_VOICE.onnx" || ! -f "$PIPER_DATA_DIR/$PIPER_VOICE.onnx.json" ]]; then
  "$PYTHON" -m piper_tts.download_voices --data-dir "$PIPER_DATA_DIR" "$PIPER_VOICE"
else
  echo "Piper voice already exists: $PIPER_DATA_DIR/$PIPER_VOICE.onnx"
fi

echo "[5/5] Loading and testing the offline speech engines..."
"$PYTHON" - <<'PY'
from pathlib import Path
from vosk import Model
from app.services.voice_service import status, synthesize_wav
vosk_model = Path("models/vosk-model-small-en-in-0.4")
assert (vosk_model / "conf" / "model.conf").is_file(), "Missing Vosk model configuration"
assert (vosk_model / "am" / "final.mdl").is_file(), "Missing Vosk acoustic model"
Model(str(vosk_model))
health = status()
assert health["speech_input_ready"], health["speech_input_error"]
assert health["speech_output_ready"], health["speech_output_error"]
audio = synthesize_wav("JARVIS offline voice check is ready.")
assert audio.startswith(b"RIFF") and len(audio) >= 44, "Speech output did not produce a valid WAV"
print("Python:", __import__("sys").executable)
print("Vosk input:", health["speech_input_engine"])
print("Speech output:", health["speech_output_engine"])
print("Piper voice:", health.get("speech_output_voice") or "eSpeak fallback")
print("Test WAV:", len(audio), "bytes")
PY
echo
echo "Offline voice setup complete."
echo "Input: Vosk Indian-English (offline)"
echo "Output: Piper neural voice (eSpeak NG fallback)"
echo "Restart JARVIS with: systemctl --user restart jarvis.service"
