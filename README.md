# Gémeo Conselheiro

A voice AI assistant that runs almost entirely on your local machine.

**Terminal mode**: hold Space to speak, release to get a response. Push-to-talk, no cloud STT, no cloud TTS.

**Phone call mode**: connect your phone over Wi-Fi for fully hands-free conversation — adaptive voice detection, no buttons, just talk.

The only data that leaves your machine is the conversation text, sent directly to Anthropic's API.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                         LAPTOP                               │
│                                                              │
│  STT  ←  faster-whisper (local · offline · CPU int8)        │
│   ↓                                                          │
│  LLM  ←  Claude API (streaming · adaptive thinking)         │
│   ↓                                                          │
│  TTS  ←  WinRT SpeechSynthesizer (local · Microsoft Hélia)  │
└──────────────────────────────────────────────────────────────┘
       ↑ raw PCM audio              ↓ WAV audio
  (Space key or phone mic)    (speakers or phone earphones)
```

---

## Modes

### Terminal — push-to-talk

```bash
python gemeo.py
```

Hold **Space** to speak, release when done. **ESC** to exit.

### Phone call — hands-free

```bash
python servidor.py
```

Your phone connects to the laptop over Wi-Fi via WebSocket. The phone is a pure handset: it streams your mic and plays back the audio. All processing runs on the laptop.

| What | Where |
|------|-------|
| Audio capture | Phone mic → raw PCM (16 kHz) |
| Voice activity detection | Laptop — adaptive energy-based VAD |
| Transcription | Laptop — faster-whisper (local, offline) |
| Reasoning | Laptop → Anthropic API → Laptop |
| TTS | Laptop — WinRT Hélia (local) |
| Audio playback | Phone earphones — WAV streamed from laptop |

The server auto-generates a self-signed TLS certificate (required so the browser can access the microphone). Accept the security warning once on first visit.

---

## Key technical note: the WinRT + ctranslate2 crash

If you build anything combining **faster-whisper** and **WinRT** on Windows, you will hit this: the process dies with **exit code 5** (`0xC0000005`, native access violation). No Python traceback. No error message. Zero output.

**Diagnosing it**

Standard debugging fails because the crash happens below Python's exception handling. The key is running Python unbuffered so prints aren't lost in the crash:

```bash
python -u gemeo.py
```

This revealed the last output was always inside `voz.py`, right at the WinRT imports. Binary-searching the imports (comment half, run, see which half crashes) isolated the exact pair:

- `ctranslate2` — faster-whisper's C extension
- `winrt.windows.media.speechsynthesis`

Each works fine alone. Together, in the wrong order, the process crashes.

**The fix**

Import `ctranslate2` before any WinRT module — even if the file doesn't use ctranslate2 directly:

```python
# voz.py — load ctranslate2's native libraries first
try:
    import ctranslate2  # noqa: F401 — import order matters, see README
except ImportError:
    pass

from winrt.windows.media.speechsynthesis import SpeechSynthesizer
```

**Why it happens**

Both `ctranslate2` and WinRT's COM runtime load native DLLs at import time and set up global/thread-local state. WinRT initializing first conflicts with how ctranslate2's CPU backend later claims resources — resulting in an access violation deep in native code, below Python's error handling. Loading `ctranslate2` first lets it claim what it needs before COM runs.

This bug is not documented anywhere. If you hit exit code 5 with this stack, this is the fix.

---

## Setup

**Requirements:** Windows 10/11 · Python 3.11+ · microphone · [Anthropic API key](https://console.anthropic.com/)

```bash
git clone https://github.com/YOUR_USERNAME/gemeo-conselheiro.git
cd gemeo-conselheiro

pip install -r requirements.txt

copy config.example.json config.json    # Windows
# cp config.example.json config.json   # Mac/Linux (WinRT TTS won't work)
```

Edit `config.json` and add your Anthropic API key:

```json
{ "api_key": "sk-ant-..." }
```

Or set the environment variable `ANTHROPIC_API_KEY` and leave the field empty.

```bash
# Verify everything works (downloads Whisper model on first run, ~460 MB)
python gemeo.py --teste

# Run
python gemeo.py
```

---

## Configuration

| Key | Default | Description |
|-----|---------|-------------|
| `api_key` | `""` | Anthropic API key. Prefer `ANTHROPIC_API_KEY` env var. |
| `modelo` | `"claude-opus-4-8"` | Claude model. |
| `max_tokens` | `1024` | Max tokens per response. |
| `whisper_modelo` | `"small"` | Whisper size: `tiny` `base` `small` `medium` `large-v3`. |
| `idioma` | `"pt"` | Language code for Whisper (e.g. `"en"`, `"es"`, `"fr"`). |
| `tecla_falar` | `"space"` | Push-to-talk key (terminal mode). |
| `tecla_sair` | `"esc"` | Exit key (terminal mode). |
| `voz_ritmo` | `1.0` | TTS speed (1.2 = 20% faster). |
| `porta` | `8443` | HTTPS port for phone call mode. |
| `codigo_acesso` | `""` | Optional passphrase for phone mode (empty = no auth). |

---

## Advisor character

Copy `caracter.example.txt` to `caracter.txt` and edit it. This is the system prompt — it defines who your AI advisor is. Write it in the language you'll speak. Responses are read aloud, so keep it prose-friendly (no bullet points or markdown).

---

## Getting the Portuguese voice (Microsoft Hélia)

WinRT has access to Windows OneCore voices — high-quality neural voices not accessible via the classic SAPI API.

To install Hélia (Portuguese, Portugal):

1. **Settings → Time & Language → Language & Region**
2. **Add a language** → search "Portuguese (Portugal)"
3. Check **Text-to-speech** and install
4. `python gemeo.py --teste` should now show: `✓ Voz portuguesa instalada: Microsoft Hélia`

If you only have pt-BR, it will be used as fallback.

---

## Project structure

```
gemeo-conselheiro/
├── gemeo.py            # Entry point: terminal push-to-talk
├── servidor.py         # Phone call mode (FastAPI + WebSocket)
├── conselheiro.py      # Claude API client (streaming + adaptive thinking)
├── audio.py            # Push-to-talk audio capture (sounddevice + keyboard)
├── transcricao.py      # Speech-to-text (faster-whisper, local + offline)
├── voz.py              # Text-to-speech (WinRT primary, pyttsx3 fallback)
├── deteccao.py         # Voice activity detection (adaptive energy-based)
├── certificado.py      # Self-signed TLS cert generation for phone mode
├── web/
│   ├── index.html      # Phone PWA (connects via WebSocket, plays audio)
│   └── app.js          # Phone-side mic capture and audio playback
├── config.example.json
├── caracter.example.txt
└── requirements.txt
```

---

## License

MIT
