# Realtime Multilingual Speech-to-Text on CPU

A small web app that streams a WAV file to a backend in real time, like one live call leg, and shows the transcript as it comes back. Speech recognition runs on CPU with **Qwen3-ASR**. Supported languages: English, Mandarin Chinese and Bahasa Indonesia.

> Status: complete prototype. Qwen3-ASR runs on CPU with live partial results, in Python or in a C runtime (faster and more accurate), with Whisper as a measured alternative. All results are in [docs/report.md](docs/report.md).

**Demo video:** [Google Drive](https://drive.google.com/drive/folders/1PEqtQyuSv45tG588szDLgy1LmkHrzCsx?usp=sharing)

## Key results (measured on a Ryzen 5 5500U laptop, 6 cores, 8 GB RAM)

| | Qwen3-ASR, Python int8 | Qwen3-ASR, C runtime | Whisper small (alternative) |
|---|---|---|---|
| Speed (RTF, lower is faster) | 1.24 | **0.68** | 0.44 |
| WER English + Indonesian, live streaming | 19.3% | **9.1%** | 15.9% |
| CER Mandarin | 0% | 0% | 0% |
| Final text after the audio ends, 1 call | 19.9 s | 11.0 s | 9.9 s |
| CPU per second of call audio, streaming | 10–13 CPU-s | **3.4–4.7 CPU-s** | 4.9–6.4 CPU-s |
| RAM | ~1.3 GB | ~2.5 GB | ~0.4 GB |

- This laptop handles about one call in real time. With more calls, latency grows while CPU stays flat: one shared model decodes one segment at a time, and that lock is the bottleneck.
- Estimated for 1,000 concurrent call legs: about 135 servers (32 vCPU) on today's measured numbers, or about 25 with the optimisations in [report section 8](docs/report.md#8-sizing-estimate-estimated-not-measured).
- Architecture and the scaling idea: [docs/architecture.md](docs/architecture.md).

## How it works

```
Web UI ──(WebSocket: 100 ms PCM chunks)──> FastAPI backend ──> Qwen3-ASR (CPU)
   ^                                              │
   └──────────(partial / final text + latency)────┘
```

1. The user picks a 16 kHz mono PCM WAV file in the browser.
2. The browser reads the WAV header, checks the format and splits the audio into 100 ms chunks.
3. Chunks are sent over a WebSocket at real-time speed (one chunk every 100 ms).
4. The backend cuts the audio into segments at pauses (or every ~8 s) and decodes them with Qwen3-ASR in the background.
5. While the caller is still speaking, partial text comes back about every second: finished segments as fixed text, the current one as a grey guess.
6. When the audio ends, the rest is decoded and the final transcript and latency numbers are shown.

See [docs/architecture.md](docs/architecture.md) and [docs/protocol.md](docs/protocol.md) for details.

## Tech stack

| Part | Choice | Why |
|------|--------|-----|
| Frontend | Plain HTML, CSS, JavaScript | No build step, and the browser can read and slice WAV files directly |
| Backend | Python 3.10+, FastAPI, Uvicorn | Qwen3-ASR tooling is Python-based; FastAPI has built-in WebSocket support |
| Streaming | WebSocket | Two-way: audio goes up and text comes down on the same connection |
| ASR | Qwen3-ASR-0.6B on CPU | Smaller model, practical on a laptop CPU |
| C runtime | [antirez/qwen-asr](https://github.com/antirez/qwen-asr) + OpenBLAS | ~1.8x less CPU and half the errors of the Python int8 path |
| Alternative | Whisper small via faster-whisper | Compared on the same pipeline |
| Load test | Python `asyncio` + `websockets` | Opens several call legs at the same time |

## Project structure

```
.
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, startup, /health
│   │   ├── config.py          # settings from .env
│   │   ├── session.py         # one call leg: decode worker, partial/final results, timing
│   │   ├── segmenter.py       # cuts the stream into segments at pauses
│   │   ├── audio.py           # WAV validation
│   │   ├── api/stream.py      # /ws/transcribe WebSocket endpoint
│   │   └── asr/               # ASR engines (dummy, qwen, qwen_cpp, whisper) behind one interface
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
├── frontend/                  # static web UI
├── loadtest/                  # concurrent stream test, sizing calculator
├── runtimes/qwen-asr-c/        # C runtime: Windows build script, shim, worker process
├── samples/                   # test audio + reference transcripts
├── scripts/                   # model download, audio conversion, offline transcription
└── docs/                      # architecture, protocol, report
```

## Requirements

- Python 3.10 or newer (tested with 3.12)
- About 2 GB of free RAM for the 0.6B model (int8 mode)
- About 2 GB of disk for the model weights
- ffmpeg (optional, only for converting audio files)
- No GPU needed

## Setup

From the project root:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r backend/requirements-dev.txt
```

Install the CPU build of torch first. Otherwise pip downloads the CUDA build, which is several GB larger and not used here.

On Linux or macOS use `python3 -m venv .venv` and `source .venv/bin/activate`.

If PowerShell says running scripts is disabled when you activate, allow it for your user once:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Create the backend config:

```powershell
copy backend\.env.example backend\.env
```

Download the model (1.8 GB, saved to `models/`, which is not committed):

```powershell
python scripts/download_model.py
```

Check the model works without the server:

```powershell
python scripts/transcribe_file.py samples/en/en_01.wav samples/zh/zh_01.wav samples/id/id_01.wav --repeat 2
```

This prints the text, processing time, real-time factor (RTF) and memory for each file. RTF below 1 means faster than real time. Use `--precision float32` or `--precision bfloat16` to compare modes.

## Run

**1. Backend** (terminal 1, with `.venv` activated):

```powershell
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Use `python -m uvicorn` rather than plain `uvicorn`. It always runs the Python from the active venv, while a bare `uvicorn` can pick up a global install that doesn't have the project's packages (`No module named 'qwen_asr'`).

Check it at http://127.0.0.1:8000/health.

**2. Frontend** (terminal 2):

```powershell
cd frontend
python -m http.server 5500
```

Open http://localhost:5500, choose a WAV file from `samples/` and press **Start**.

`ASR_ENGINE=dummy` in `.env` runs everything without the model. Set it to `qwen` to use Qwen3-ASR in Python, `qwen_cpp` for the C runtime (build it first, see below) or `whisper` for the alternative model. The model takes about a minute to load, so wait for `ASR engine ready` in the backend log before pressing Start.

## ASR model and runtime

| Setting | Value | Why |
|---------|-------|-----|
| Model | `Qwen/Qwen3-ASR-0.6B` | Smaller of the two Qwen3-ASR sizes. The 1.7B model is more accurate but about 3x heavier, too much for an 8 GB laptop |
| Runtime | `qwen-asr` package (Hugging Face Transformers backend) on PyTorch CPU | The official package. Its vLLM backend supports native streaming but needs a GPU |
| Precision | `int8` (default) | Linear layers use dynamic int8 quantization, convolutions run in float32, the rest stays bf16. About 5–10x faster than plain bf16 on this laptop and uses ~1.2 GB RAM. See [docs/report.md](docs/report.md) for how this was found |
| Warm-up | One silent decode at startup | The first decode is several times slower; this keeps that cost away from the first caller |
| Threads | `CPU_THREADS=4` | Measured: 4 threads is as fast as 6 with 35% less CPU. Text generation is step by step, so more threads help little |
| Language | `en` → English, `zh` → Chinese, `id` → Indonesian, `auto` → detected by the model | Forcing the language skips detection and avoids mixed-language mistakes |
| Concurrency | One shared model, one decode at a time (lock) | Loading a model per call would multiply RAM; parallel calls queue instead |
| Token limit | 12 + 8 tokens per second of audio | A cut-off snippet can make the model repeat words; a tight limit stops that quickly |

### C runtime (recommended)

The same model in pure C ([antirez/qwen-asr](https://github.com/antirez/qwen-asr)) with OpenBLAS. It runs the original bf16 weights with AVX2 kernels, so there's no int8 accuracy loss. On this laptop: RTF 0.68 vs 1.24, half the word errors, ~2.5 GB RAM instead of ~1.3 GB (report section 9).

Upstream supports only Linux/macOS. `runtimes/qwen-asr-c/` adds a small Windows `mmap` shim and `asr_worker.c`, a process that keeps the model loaded and transcribes PCM sent over stdin. The backend starts it and talks to it (`app/asr/cpp_engine.py`).

Build it once. It needs [MSYS2](https://www.msys2.org/) with the MinGW gcc package (`pacman -S mingw-w64-x86_64-gcc`) and git:

```powershell
.\runtimes\qwen-asr-c\build.ps1
```

The script downloads the source at a fixed commit and the official OpenBLAS build, then compiles `runtimes\qwen-asr-c\bin\asr_worker.exe`. Then set `ASR_ENGINE=qwen_cpp` in `backend/.env`. It uses the same `MODEL_DIR` and `CPU_THREADS`.

The command-line tool is built too, handy for a quick check:

```powershell
.\runtimes\qwen-asr-c\bin\qwen_asr.exe -d models\Qwen3-ASR-0.6B -i samples\en\en_01.wav -t 4
```

### Alternative model: Whisper

```powershell
pip install -r backend/requirements-whisper.txt
```

Set `ASR_ENGINE=whisper` and `WHISPER_MODEL=small` (default). The model downloads on first start. It's faster on whole files and needs ~0.4 GB RAM, but costs more CPU when streaming and makes more errors on Indonesian (report section 10).

## Streaming settings

| Setting | Default | Meaning |
|---------|---------|---------|
| `PARTIAL_INTERVAL_MS` | 1000 | Re-decode the current segment after this much new audio. Lower = more frequent partials, more CPU |
| `MAX_SEGMENT_MS` | 8000 | Longest segment before a forced cut. Longer = fewer cut words, but slower partials |
| `MIN_SILENCE_MS` | 600 | Pause length that ends a segment |
| `SILENCE_RMS` | 0.01 | Loudness below which a 20 ms frame counts as silence (0..1 scale) |

How partials work is explained in [docs/protocol.md](docs/protocol.md). Measured latency is in [docs/report.md](docs/report.md).

All of these can be changed in `backend/.env`. Set `LOG_LEVEL=DEBUG` to log every model call with its timing and text.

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
python -m pytest
```

Tests always use the dummy engine, so they run in a few seconds without the model.

## Measuring

Stop other copies of the backend first: a second loaded model skews every number.

**Accuracy** (WER for English/Indonesian, CER for Mandarin) against the `.txt` references in `samples/`, both for the whole file and for the live streaming path:

```powershell
python scripts/evaluate_accuracy.py --out docs/results
```

**Load test**: 1 to 4 calls at once, each streaming a sample in real time, with server CPU and RAM read from `/metrics`. Start the backend, then:

```powershell
python loadtest/run_load_test.py --levels 1 2 3 4
```

It prints per-call latency and accuracy plus a summary per level, and saves CSV/Markdown to `loadtest/results/` (use `--out docs/results` to keep a run).

**Thread scaling** of a single decode:

```powershell
python scripts/benchmark_threads.py samples/id/id_01.wav --threads 1 2 4 6
```

**Sizing estimate** for 50–1,000 call legs from measured numbers:

```powershell
python loadtest/sizing.py --cpu-per-audio 3.2 --rss-mb 1300 --threads-per-worker 2
```

`GET /metrics` on the backend returns the server process's CPU seconds, memory and active calls.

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
