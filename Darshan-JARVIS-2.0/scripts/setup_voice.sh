#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ $EUID -eq 0 ]]; then
  echo "Run this script as your normal signed-in desktop user, not with sudo." >&2
  exit 1
fi

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "JARVIS virtual environment not found. Run the JARVIS installer first." >&2
  exit 1
fi

echo "=== DARSHAN JARVIS OFFLINE VOICE SETUP ==="
echo "[1/4] Installing Linux audio / speech output tools..."
if ! command -v espeak-ng >/dev/null 2>&1; then
  if ! command -v sudo >/dev/null 2>&1; then
    echo "sudo is required once to install espeak-ng. Install it with your system administrator." >&2
    exit 1
  fi
  sudo dnf install -y espeak-ng
fi

if ! command -v unzip >/dev/null 2>&1; then
  sudo dnf install -y unzip
fi
if ! command -v curl >/dev/null 2>&1; then
  sudo dnf install -y curl
fi

echo "[2/4] Installing Vosk in the JARVIS Python environment..."
"$ROOT/.venv/bin/python" -m pip install "vosk>=0.3.45"

MODEL_NAME="vosk-model-small-en-in-0.4"
MODEL_DIR="$ROOT/models/$MODEL_NAME"
MODEL_URL="https://alphacephei.com/vosk/models/$MODEL_NAME.zip"

echo "[3/4] Installing lightweight Indian-English speech model..."
mkdir -p "$ROOT/models"
if [[ -f "$MODEL_DIR/conf/model.conf" && -f "$MODEL_DIR/am/final.mdl" ]]; then
  echo "Speech model already exists: $MODEL_DIR"
else
  TMP_DIR="$(mktemp -d)"
  trap 'rm -rf "$TMP_DIR"' EXIT
  echo "Downloading approximately 36 MB from the official Vosk model archive..."
  curl --fail --location --retry 3 --output "$TMP_DIR/model.zip" "$MODEL_URL"
  unzip -q "$TMP_DIR/model.zip" -d "$TMP_DIR/unpacked"
  if [[ ! -f "$TMP_DIR/unpacked/$MODEL_NAME/conf/model.conf" || ! -f "$TMP_DIR/unpacked/$MODEL_NAME/am/final.mdl" ]]; then
    echo "Downloaded archive did not contain the expected model folder." >&2
    exit 1
  fi
  rm -rf "$MODEL_DIR"
  mv "$TMP_DIR/unpacked/$MODEL_NAME" "$MODEL_DIR"
fi

echo "[4/4] Checking microphone and speech output availability..."
"$ROOT/.venv/bin/python" - <<'PY'
import shutil
from vosk import Model
from pathlib import Path

model = Path("models/vosk-model-small-en-in-0.4")
assert (model / "conf" / "model.conf").is_file(), "Missing Vosk model configuration"
assert (model / "am" / "final.mdl").is_file(), "Missing Vosk acoustic model"
assert shutil.which("espeak-ng") or shutil.which("espeak"), "eSpeak NG is missing"
# Load once to make sure the extracted acoustic model is readable.
Model(str(model))
print("Python executable:", __import__("sys").executable)
print("Vosk package:", __import__("vosk").__file__)
print("Speech model:", model.resolve())
print("Offline speech recognition: READY")
print("Offline speech output:", shutil.which("espeak-ng") or shutil.which("espeak"))
PY

echo
echo "Voice setup complete."
echo "Speech recognition: Vosk Indian-English (offline)"
echo "Speech output:      eSpeak NG (offline)"
echo "Restart JARVIS with: systemctl --user restart jarvis.service"
