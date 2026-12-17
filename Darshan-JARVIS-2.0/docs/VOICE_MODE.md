# JARVIS hands-free offline voice

The Voice Cockpit starts microphone capture automatically after the authenticated local session and speech-service health check succeed. It uses browser Web Audio capture, RMS-based voice activity detection with a short pre-roll, local Vosk Indian-English recognition, the existing JARVIS agent command/approval flow, and Piper for offline speech output. eSpeak NG remains an offline fallback.

Conversation loop: detect speech; finalize after a pause or utterance limit; stop microphone capture before transcription and playback; transcribe with Vosk; submit the request; play the spoken response to completion; reopen the microphone. This prevents JARVIS from transcribing its own speaker output. There is one microphone pause/resume control; the orb is decorative and there is no separate voice-output toggle. Text chat, vision, approvals and engineering workspaces remain available.

On Rocky Linux:
```bash
cd ~/Works/Darshan-JARVIS-2.0
source .venv/bin/activate
bash scripts/setup_voice.sh
systemctl --user restart jarvis.service
```

The setup installs `vosk` and `piper-tts`, downloads `vosk-model-small-en-in-0.4` and the Piper `en_US-lessac-medium` voice into `models/piper`, then verifies local WAV generation. Override `JARVIS_PIPER_VOICE` or `JARVIS_PIPER_DATA_DIR` in the private local `.env` file for another downloaded voice. Piper is invoked using a fixed argument vector and `shell=False`; speech text is passed after `--` and is never evaluated by a shell.

Microphone access must be granted to the local desktop app. If permission is denied or no input device exists, the cockpit reports the issue and offers RESUME MIC for retry. Voice activity detection is energy/silence based; noisy rooms or distant microphones may require microphone placement or gain adjustments.
