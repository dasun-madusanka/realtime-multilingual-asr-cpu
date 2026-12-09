# Realtime Multilingual Speech-to-Text on CPU

A small web app that streams a WAV file to a backend in real time, like one live call leg, and shows the transcript as it comes back. Speech recognition runs on CPU with **Qwen3-ASR**. Supported languages: English, Mandarin Chinese and Bahasa Indonesia.

> Status: work in progress. The streaming pipeline works end to end with a dummy engine. Qwen3-ASR integration is next.

## How it works

```
Web UI ──(WebSocket: 100 ms PCM chunks)──> FastAPI backend ──> Qwen3-ASR (CPU)
   ^                                              │
   └──────────(partial / final text + latency)────┘
```

1. The user picks a 16 kHz mono PCM WAV file in the browser.
2. The browser reads the WAV header, checks the format and splits the audio into 100 ms chunks.
3. Chunks are sent over a WebSocket at real-time speed (one chunk every 100 ms).
4. The backend buffers the audio for that call and runs Qwen3-ASR on it.
5. Recognized text and latency numbers are sent back and shown in the UI.

See [docs/architecture.md](docs/architecture.md) and [docs/protocol.md](docs/protocol.md) for details.

## Tech stack

| Part | Choice | Why |
|------|--------|-----|
| Frontend | Plain HTML, CSS, JavaScript | No build step, and the browser can read and slice WAV files directly |
| Backend | Python 3.10+, FastAPI, Uvicorn | Qwen3-ASR tooling is Python-based; FastAPI has built-in WebSocket support |
| Streaming | WebSocket | Two-way: audio goes up and text comes down on the same connection |
| ASR | Qwen3-ASR-0.6B on CPU | Smaller model, practical on a laptop CPU |
| Load test | Python `asyncio` + `websockets` | Opens several call legs at the same time |

## Project structure

```
.
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, startup, /health
│   │   ├── config.py          # settings from .env
│   │   ├── session.py         # one call leg: audio buffer + timing
│   │   ├── audio.py           # WAV validation
│   │   ├── api/stream.py      # /ws/transcribe WebSocket endpoint
│   │   └── asr/               # ASR engines (dummy, qwen) behind one interface
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
├── frontend/                  # static web UI
├── loadtest/                  # concurrent stream test
├── samples/                   # test audio + reference transcripts
├── scripts/                   # model download, audio conversion
└── docs/                      # architecture, protocol, report
```

## Requirements

- Python 3.10 or newer
- About 4 GB of free RAM for the 0.6B model
- ffmpeg (optional, only for converting audio files)
- No GPU needed

## Setup

From the project root:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements-dev.txt
```

On Linux or macOS use `python3 -m venv .venv` and `source .venv/bin/activate`.

Create the backend config:

```powershell
copy backend\.env.example backend\.env
```

Download the model (a few GB, saved to `models/`, which is not committed):

```powershell
python scripts/download_model.py
```

## Run

**1. Backend** (terminal 1):

```powershell
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Check it at http://127.0.0.1:8000/health.

**2. Frontend** (terminal 2):

```powershell
cd frontend
python -m http.server 5500
```

Open http://localhost:5500, choose a WAV file from `samples/` and press **Start**.

`ASR_ENGINE=dummy` in `.env` runs everything without the model. Set it to `qwen` to use Qwen3-ASR.

## Audio format

The input must be **16 kHz, mono, 16-bit Linear PCM WAV**. To convert another file:

```powershell
.\scripts\convert_audio.ps1 input.mp3 samples\en\en_02.wav
```

## Chunk size

Audio is sent in **100 ms chunks** (1,600 samples = 3,200 bytes). Smaller chunks such as 20 ms are closer to telephony packets but add per-message overhead. The model doesn't benefit from them either, because it needs a few hundred milliseconds of audio before it can recognize anything. 100 ms keeps the stream close to real time with low overhead. The value is set in `frontend/js/config.js`.

## Tests

```powershell
cd backend
pytest
```

## Load test

With the backend running:

```powershell
python loadtest/run_load_test.py samples/en/en_01.wav --streams 4 --language en
```

Results are printed and saved as CSV in `loadtest/results/`.

## Error handling

| Case | Behaviour |
|------|-----------|
| Wrong file type, sample rate, channels or bit depth | Rejected in the browser with a message; the backend also checks the sample rate |
| Audio sent before `start` | Server replies with an error message |
| Backend not running or connection lost | UI shows a connection error and stops streaming |
| Client disconnects mid-call | Server logs it and frees the session |
| Model failure | Logged on the server; the client gets an error message |

## Results

See [docs/report.md](docs/report.md) for hardware, latency, CPU/memory, accuracy, the concurrency test and sizing estimates.
