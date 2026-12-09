# Report

## 1. Test machine

| Item | Value |
|------|-------|
| CPU | AMD Ryzen 5 5500U (6 cores / 12 threads) |
| RAM | 8 GB |
| OS | Windows 11 |
| Model | Qwen3-ASR-0.6B |
| Runtime | `qwen-asr` 0.0.6 (Transformers 4.57.6 backend), PyTorch 2.15.0 CPU, Python 3.12 |
| C runtime | antirez/qwen-asr @ 9246942 + OpenBLAS 0.3.34, MSYS2 gcc 12.1 (section 9) |
| Alternative | faster-whisper 1.2.1 (CTranslate2 4.9.2), Whisper small int8 (section 10) |
| CPU features | AVX2, no AVX-512 / no hardware bf16 |
| Free RAM during tests | ~0.7–1.5 GB (other apps open), which matters for the results below |

## 2. Approach

### CPU runtime tuning (measured, 2026-12-09)

Getting the model fast enough on this laptop took several rounds. Times are processing time per clip; RTF = processing time / audio length (below 1 = faster than real time).

| Attempt | zh_01 (4.2 s) | id_01 (11.6 s) | Process RAM | What happened |
|---------|---------------|----------------|-------------|---------------|
| float32 | did not finish in 8 min | - | 4.7 GB committed, 0.3 GB resident | Not enough free RAM, Windows swapped the model to disk |
| bfloat16 | 43.8 s (RTF 10.4) | 98.9 s (RTF 8.5) | ~1.2 GB | Fits in RAM but the CPU has no bf16 hardware, so it's emulated |
| int8 linear layers, cold first call | 30.0 s (RTF 7.1) | - | ~2.1 GB | Only first-call timing, which includes one-time setup |
| int8, warm | 11.0 s (RTF 2.6) | - | ~1.4 GB | Profiler showed 62% of time in 3 bf16 conv calls (`_slow_conv2d_forward`) |
| **int8 + float32 convs, warm** | **4.4 s (RTF 1.04)** | **19.7 s (RTF 1.7)** | **~1.2 GB** | Current default |

Micro-benchmark of one 1024x3072 linear layer (batch 64, 6 threads) that explains the choice:

| Precision | Time |
|-----------|------|
| bf16 | 45.0 ms |
| fp32 | 16.6 ms |
| int8 dynamic | 8.6 ms |

How int8 is applied (`backend/app/asr/qwen_engine.py`):
- Model is loaded in bf16, so loading never needs the full fp32 copy in RAM.
- Each `nn.Linear` is replaced by a dynamic int8 version. Large layers (the 151k x 1024 output layer) are converted in 8,192-row slices, because converting it in one go ran out of memory.
- Convolutions are kept in fp32 (tiny weights, but bf16 conv has no fast kernel here).
- A one-second silent decode runs at startup, because the first call is 3–5x slower than later ones.

Accuracy impact seen so far: Chinese output unchanged. Indonesian output lost capitalisation and one more word was misheard compared to bf16. To be measured properly with WER/CER in the accuracy section.

### Live partial results

The official Qwen3-ASR streaming API only exists for the vLLM backend, which needs a GPU. On CPU the
streaming behaviour is built in the backend instead (`backend/app/segmenter.py`, `backend/app/session.py`):

1. Incoming audio is cut into segments at pauses (>= 600 ms below an RMS of 0.01), or after 8 s at the
   quietest 20 ms frame of the last 1.5 s, so a forced cut rarely lands inside a word.
2. Each finished segment is decoded once. Its text becomes **stable** and is never decoded again, so the
   cost per call grows linearly with its length instead of quadratically.
3. The segment still being spoken is re-decoded once at least 1 s of new audio has arrived. That gives
   the **unstable** (grey) text in the UI.
4. Each call has at most one decode running. When the CPU is slower than real time, partials arrive less
   often instead of piling up in a queue.

What was tried while building this (measured on the clips in `samples/`):

| Change | Effect |
|--------|--------|
| Fixed `max_new_tokens=256` for every decode | id_01 final arrived 40 s after the audio ended. A short cut-off snippet can loop on repeated words until the token limit |
| Token budget from audio length (12 + 8 per second) | id_01 final dropped to 17 s |
| Lead-in before speech 300 ms → 1 s | "telepon **saat lid**" became "Telepon **satelit**" in an isolated test; first text arrives ~1 s sooner |
| Passing earlier text as `context` to the next segment | **Rejected.** Fixed one boundary word in an isolated test, but in the full stream the model repeated the context in its output (sentences appeared twice) and decodes got slower |

## 3. Chunk size

The client sends **100 ms chunks** (1,600 samples = 3,200 bytes):

- 20 ms (telephony packet size) would mean 50 WebSocket messages per second per call for no gain, since the
  model needs at least ~1 s of audio before it can say anything useful.
- 100 ms keeps the stream close to real time and the silence detector still works at 20 ms resolution on
  the server, because it splits chunks into 20 ms frames itself.
- Partial decodes run every ~1 s of new audio, independent of the chunk size.

## 4. Latency (measured, 2026-12-09)

One stream at a time, real-time pacing, `PRECISION=int8`, 6 threads, ~0.7 GB free RAM.

| Clip | Audio | First text | Final after audio end | Model calls | Model CPU time |
|------|-------|------------|-----------------------|-------------|----------------|
| zh_01 | 4.2 s | 2.8 s | 5.6 s | 3 | 9.0 s |
| id_01 | 11.6 s | 2.6 s | 20.6 s | 5 | 31.4 s |
| id_02 | 14.8 s | 3.6 s | 19.0 s | 4 | 32.6 s |
| en_01 | 15.1 s | 3.2 s | 30.3 s | 6 | 44.5 s |

- **First text** is good: 2.5–3.6 s after the caller starts speaking.
- **Final text** is slow: model time is 2–3x the audio length, so work piles up during the call and the
  final arrives 5–30 s after the caller stops. Each decode alone runs at RTF ~1.0–1.7 on this laptop, and the
  partial re-decodes add the rest.
- Runs vary by several seconds, mostly from memory pressure (other apps were open, ~0.7 GB free RAM).
- Segment boundaries cost some accuracy compared with decoding the whole file at once, for example
  "jarak. Pandangan jelas" instead of "jarak pandang yang jelas" at the 8 s cut in id_01.

## 5. CPU and memory (measured)

How it was measured: the backend exposes `GET /metrics` (cumulative CPU seconds and RSS of the server
process). The load test polls it every second, so the numbers cover the server only, not the load
generator. `scripts/benchmark_threads.py` measures one decode in isolation.

**Memory**
- Model process at steady state: **~1.2–1.4 GB** RSS (int8). Peak during start-up ~2.3 GB while weights
  are converted, so several workers on one server should start one after another.
- Memory doesn't grow with the number of calls: all calls share one model; a call only adds its audio
  buffer (32 KB per second of audio).
- RSS readings on this laptop are noisy because Windows pages memory out under pressure (~1.3 GB free).

**CPU**
- With one model and `CPU_THREADS=6`, server CPU stayed at **45–50% of the 12 logical CPUs** however many
  calls were running. Only one decode runs at a time, so extra calls wait instead of using the idle cores.
- Thread scaling of a single decode ([results/threads.md](results/threads.md)):

| Threads | RTF | CPU-s per audio-s | Speed-up |
|---|---|---|---|
| 1 | 1.88 | 1.86 | 1.0x |
| 2 | 1.31 | 2.59 | 1.4x |
| 4 | 1.24 | 4.82 | 1.5x |
| 6 | 1.25 | 7.32 | 1.5x |

  Generating text is one token after another, and each step is too small to split well across threads.
  Six threads buy 1.5x speed for 4x the CPU. Consequences:
  - Default changed to `CPU_THREADS=4`: same speed as 6, 35% less CPU.
  - At scale, many workers with 1–2 threads each are 2–4x cheaper per call than one wide worker.
- Live streaming costs ~1.7x the CPU of decoding the same audio once (12.7 vs 7.3 CPU-s per audio-s at
  6 threads), because the in-progress segment is decoded again for every partial.

## 6. Accuracy (measured)

`scripts/evaluate_accuracy.py`, full results in [results/accuracy.md](results/accuracy.md).
WER for English and Indonesian, CER for Mandarin (no spaces between words). Text is lowercased and
punctuation removed before scoring.

| File | Offline int8 | Streaming int8 | Offline bf16 |
|------|--------------|----------------|--------------|
| en_01 (WER) | 2.6% (1/38) | 0.0% (0/38) | 0.0% |
| id_01 (WER) | 8.3% (2/24) | 33.3% (8/24) | 4.2% |
| id_02 (WER) | 42.3% (11/26) | 34.6% (9/26) | 19.2% |
| zh_01 (CER) | 0.0% (0/13) | 0.0% (0/13) | 0.0% |
| **All WER** | **15.9%** (14/88) | **19.3%** (17/88) | **6.8%** (6/88) |

- *Offline* = whole file in one decode. *Streaming* = cut into segments like the live server, i.e. what
  a caller gets. *bf16* = outputs recorded in section 2 (same day, same files), scored afterwards.
- **English and Mandarin are near perfect** in every mode.
- **Indonesian suffers from int8**: id_02 goes from 19.2% (bf16) to 42.3% (int8). The int8 output has
  invented words ("meremeka", "nyanyi"). So the 5–10x speed-up of int8 has a real accuracy cost for
  Indonesian. Options: per-channel or weight-only int8, keeping attention layers in higher precision, or
  bf16 on a CPU with native bf16 (AVX-512-BF16 / AMX).
- **Segmenting costs accuracy at the cuts**: id_01 drops from 8.3% to 33.3%, mostly around the forced
  8 s cut ("jarak. Pandangan jelas kesalit" vs "jarak pandang yang jelas ke satelit").
- Scoring caveat: the id_02 reference ends with the abbreviation "dll.", while the model writes
  "dan lain-lain". That counts as 3 errors (1 substitution + 2 insertions) for a correct result, so 3 of
  bf16's 5 errors on id_02 are this.
- With 4 clips this is a sanity check, not a benchmark. A fair comparison needs 50–100 clips per
  language, e.g. the FLEURS test split.

## 7. Concurrency test (measured)

`loadtest/run_load_test.py --levels 1 2 3 4`, calls start 250 ms apart, each streams a different sample at
real-time speed (en, id, id, zh), `CPU_THREADS=6`. Raw data: `results/load_20261209-191723_*`.

| Streams | Avg first text | Avg final after audio end | Max final after audio end | Avg WER/CER | Avg CPU | Peak RAM | CPU-s per audio-s |
|---|---|---|---|---|---|---|---|
| 1 | 4.2 s | 19.9 s | 19.9 s | 0.0% | 45% | 2.3 GB* | 12.7 |
| 2 | 3.2 s | 35.4 s | 36.3 s | 16.7% | 48% | 1.4 GB | 10.8 |
| 3 | 3.8 s | 57.6 s | 60.6 s | 22.7% | 49% | 1.2 GB | 10.7 |
| 4 | 10.3 s | 48.0 s | 63.8 s | 17.0% | 49% | 1.2 GB | 10.0 |

\* includes the start-up peak; steady state ~1.2–1.4 GB.

What happens as calls are added:
- **First text stays fast (2.5–5 s) for the first 3 calls**, because new segments of a waiting call are
  picked up between other calls' decodes. At 4 calls the last one (zh_01) waited 24.5 s for its first text.
- **Final latency grows with every call** (20 s → 35 s → 58 s), while CPU stays flat at ~49%. The bottleneck
  is the single model lock, not the CPU: calls queue for the one decoder.
- Accuracy doesn't change with load (same text per file at every level); the average moves only because
  different files are in the mix.
- **Capacity of this laptop: 1 concurrent call**, and even that one isn't truly real time (final text
  ~20 s late for 15 s of speech). First-text latency is fine up to ~3 calls.

## 8. Sizing estimate (estimated, not measured)

Method ([../loadtest/sizing.py](../loadtest/sizing.py), output in [results/sizing.md](results/sizing.md)):

```
vCPU    = calls x CPU-s per audio-s x speech share x (1 + 30% headroom)
workers = vCPU / threads per worker             (one model process each)
RAM     = workers x private RAM + per server (4 GB OS + shared weights)
servers = max(vCPU / 32, RAM / usable RAM)      (32 vCPU / 64 GB servers)
```

Every scenario uses **2 threads per worker**: the smallest setting that keeps one call faster than
real time (1 thread gives RTF 1.88 in Python and 1.04 in C, too slow to keep up).

Inputs:

| Scenario | CPU-s per audio-s | Where it comes from | RAM per worker |
|---|---|---|---|
| A. Python int8 | 4.5 | 2.59 (2-thread decode, measured) x 1.74 streaming overhead (measured) | 1.3 GB private |
| C. C runtime, bf16 | 3.3 | 1.45 (2-thread decode, measured) x 2.3 streaming overhead (measured) | ~1.0 GB private + 1.8 GB shared per server* |
| B. Optimised C runtime | 1.0 | assumptions below | same as C |

\* The C runtime memory-maps the weight file, so workers on one server share it. The split (1.75 GB
mapped, ~1.0 GB private for the f32 encoder copy and decoder buffers) is from the runtime's README; I
couldn't confirm it here because Windows trims pages when only ~1 GB is free.

| Call legs | A. Python int8: vCPU / RAM / servers | C. C runtime: vCPU / RAM / servers | B. Optimised: vCPU / RAM / servers |
|---|---|---|---|
| 50 | 293 / 227 GB / **10** | 215 / 149 GB / **7** | 39 / 32 GB / **2** |
| 100 | 585 / 448 GB / **19** | 429 / 297 GB / **14** | 78 / 57 GB / **3** |
| 200 | 1,170 / 891 GB / **37** | 858 / 586 GB / **27** | 156 / 107 GB / **5** |
| 500 | 2,925 / 2,226 GB / **92** | 2,145 / 1,468 GB / **68** | 390 / 271 GB / **13** |
| 1,000 | 5,850 / 4,446 GB / **183** | 4,290 / 2,928 GB / **135** | 780 / 535 GB / **25** |

All three are CPU-bound; RAM is never the limit.

How B gets from 3.3 to 1.0 CPU-s per audio-s (assumptions, none measured here):
- **Server CPU with AVX-512 / AMX** runs the matrix maths ~1.5–2x faster per core than this laptop's AVX2.
- **Partials every 2 s instead of 1 s**: streaming overhead drops from ~2x towards ~1.3x.
- **Batching**: decoding segments from several calls together reads the weights once for all of them.
  This is usually the biggest win when there are many calls.
- **Speech 60% of call time**: one call leg carries one person's voice, and the segmenter already skips
  silence, so no CPU is used while that person listens.

Reasoning notes:
- The rate is per call, so the estimate is linear. Real systems get slightly better per call at scale
  (batching, silence on many calls at once), and the headroom covers peaks.
- Correction: an earlier version of this table used 3.2 CPU-s per audio-s for Python, which was the
  1-thread cost paired with 2-thread workers. It is now 4.5, the consistent 2-thread number.
- The first thing to measure on a real server is the same thread-scaling table and a load test with
  several workers. Its CPU-s per audio-s replaces the numbers above.

## 9. C++ runtime investigation (measured)

### Options looked at

| Runtime | What it is | Windows | Result |
|---|---|---|---|
| [antirez/qwen-asr](https://github.com/antirez/qwen-asr) | Pure C, loads the HF safetensors directly, bf16 weights, AVX2 kernels + BLAS | Linux/macOS only | **Built and used** (with a small Windows shim) |
| [CrispASR](https://github.com/CrispStrobe/CrispASR) | C++ / ggml (whisper.cpp fork) with a Qwen3-ASR backend, GGUF models | needs CMake + MSVC; no CPU-only Windows binary | Not tried, no CMake/MSVC on this machine |
| [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp) + [Qwen3-ASR GGUF](https://huggingface.co/handy-computer/Qwen3-ASR-0.6B-gguf) | ggml, Q8_0 850 MB, reported WER same as bf16 on LibriSpeech | needs CMake + Vulkan SDK / MSVC | Not tried, same reason |

### What was done

- `runtimes/qwen-asr-c/build.ps1` downloads antirez/qwen-asr at a fixed commit and the official OpenBLAS
  0.3.34 build, then compiles with MSYS2 gcc 12 (`-O3 -march=native`).
- The code is POSIX only in one place: `mmap` for the weights. `win_compat/` adds a read-only `mmap`
  using `CreateFileMapping` and a `sysconf` for the CPU count. No changes to the upstream source.
- `asr_worker.c` is a small long-running wrapper: it loads the model once and reads
  `"<language> <samples>\n" + PCM` from stdin, answers one line of text. The backend talks to it from
  `app/asr/cpp_engine.py`, so it's just another engine: `ASR_ENGINE=qwen_cpp`. The segmenter, partials,
  WebSocket protocol and UI are unchanged.
- Without BLAS it was 0.10x real time (encoder 109 s for 15 s of audio). With OpenBLAS: 1.10x.

### Results (same samples, same scripts)

Single decode, id_01 (11.6 s), [results/threads.md](results/threads.md):

| Threads | Python int8: RTF / CPU-s per audio-s | C runtime bf16: RTF / CPU-s per audio-s |
|---|---|---|
| 1 | 1.88 / 1.86 | 1.04 / 1.03 |
| 2 | 1.31 / 2.59 | 0.83 / 1.45 |
| 4 | 1.24 / 4.82 | **0.68 / 2.04** |
| 6 | 1.25 / 7.32 | 0.74 / 3.14 |

Accuracy, [results/accuracy_qwen_cpp.md](results/accuracy_qwen_cpp.md):

| | Python int8 offline / streaming | C runtime offline / streaming |
|---|---|---|
| WER (en + id) | 15.9% / 19.3% | **8.0% / 9.1%** |
| CER (zh) | 0% / 0% | 0% / 0% |

Load test, 1–4 calls (Python at 6 threads, C at 4), `results/load_20261209-191723_*` and `load_20261209-202113_*`:

| Streams | Final after audio end: Python / C | CPU-s per audio-s: Python / C | Avg CPU: Python / C |
|---|---|---|---|
| 1 | 19.9 s / **11.0 s** | 12.7 / 4.7 | 45% / 22% |
| 2 | 35.4 s / **20.3 s** | 10.8 / 4.0 | 48% / 24% |
| 3 | 57.6 s / **31.5 s** | 10.7 / 3.4 | 49% / 24% |
| 4 | 48.0 s / **31.1 s** | 10.0 / 3.4 | 49% / 24% |

What this shows:
- **The C runtime is better on every axis except RAM**: ~1.8x less CPU per audio second, ~1.8x lower
  final latency, and half the word errors, because it runs the original bf16 weights with hand-written
  AVX2 bf16 kernels instead of emulated bf16 or lossy int8.
- **RAM**: ~2.3–2.7 GB per process vs ~1.2–1.4 GB, since the encoder is kept in f32. Part of it is the
  shared mmap of the weights (see section 8).
- **Same bottleneck**: CPU stays at ~24% while latency grows with calls. One worker still decodes one
  segment at a time; the scaling idea (many workers) applies to both runtimes.
- Not tried: int8/Q8 in C (antirez only has it on GPU; transcribe.cpp has Q8_0 GGUF on CPU), which
  would cut RAM and likely CPU further.

## 10. Alternative model comparison (measured)

**Whisper small** (244M parameters, multilingual) through **faster-whisper** 1.2.1 (CTranslate2, int8),
greedy decoding like Qwen. Plugged in as `ASR_ENGINE=whisper` ([../backend/app/asr/whisper_engine.py](../backend/app/asr/whisper_engine.py)),
so it runs through the same segmenter, server and scripts.

| | Qwen3-ASR 0.6B, Python int8 | Qwen3-ASR 0.6B, C runtime bf16 | Whisper small, int8 |
|---|---|---|---|
| WER en+id, offline / streaming | 15.9% / 19.3% | **8.0% / 9.1%** | 13.6% / 15.9% |
| CER zh | 0% | 0% | 0% |
| RTF, one 11.6 s decode, 4 threads | 1.24 | 0.68 | **0.44** |
| CPU-s per audio-s, single decode, 1 thread | 1.86 | 1.03 | **0.77** |
| CPU-s per audio-s, live streaming (load test) | 10.0–12.7 (6 thr) | **3.4–4.7** | 4.9–6.4 |
| Final after audio end, 1 / 4 calls | 19.9 / 48.0 s | 11.0 / 31.1 s | **9.9** / 37.0 s |
| First text, 4 calls (avg) | 10.3 s | **7.5 s** | 22.4 s |
| RAM | ~1.3 GB | ~2.5 GB | **~0.35–0.5 GB** |
| Languages | 30 + 22 Chinese dialects | same | 99 |

Sources: [results/accuracy_whisper_small.md](results/accuracy_whisper_small.md), [results/threads.md](results/threads.md),
`results/load_20261209-202819_*`.

Findings:
- **Whisper is the fastest for one whole file and needs ~5x less RAM**, but it **gets more expensive when
  streaming**. Whisper always processes a 30 s window, padding short audio with silence, so each 1–2 s
  partial costs almost as much as a full segment. With 3–4 calls its first-text latency jumped to
  17–22 s, worse than both Qwen runtimes.
- **Accuracy**: Whisper small makes more errors on Indonesian ("satellite" for "satelit", "saluler",
  "menelopon") and English than Qwen in bf16. Chinese was perfect for all three.
- **Pick**: for live calls, Qwen3-ASR in the C runtime. Whisper small is the better choice when RAM is
  tight or for offline batch transcription. Whisper's well-known weakness of inventing text on silence
  didn't show up here because the segmenter never sends silence-only audio.

Not tried (from reading only): SenseVoice-Small (non-autoregressive, very fast, but no Indonesian) and
Whisper large-v3-turbo (more accurate, ~3–4x the CPU of small).

## 11. Limitations

- **Small test set**: 4 clips, ~45 s of audio. Enough to compare runtimes on the same audio, not to state
  a model's accuracy. Use 50–100 clips per language (e.g. FLEURS test) for that.
- **Noisy machine**: a laptop with ~1 GB free RAM and other apps running. Windows paged memory out
  during some runs, so RAM figures are approximate and the timing is a few % noisy (best of 2 runs used).
- **Not telephony audio**: the clips are clean 16 kHz recordings. Real calls are 8 kHz, compressed and
  noisy; accuracy will be lower and needs its own test.
- **One model per server process** in the current code: one decode at a time, so concurrency is limited
  by design (sections 7, 9). Multi-worker scaling is designed (architecture.md) but not built.
- **Streaming is re-decoding**, not true incremental decoding: every partial re-reads the current segment.
  Simple and robust, but it costs ~2x the CPU of a single decode.
- **Energy-based segmenter**: works on these clips; background noise or music would need a real VAD
  (e.g. Silero).
- **Scoring**: simple normalisation; abbreviations ("dll." vs "dan lain-lain") and numbers written as
  words vs digits count as errors.
- **Sizing is extrapolated** from one laptop; section 8 shows which numbers are measured and which assumed.
- The C runtime is built with `-march=native`, so the binary is tuned to the build machine; build it on
  the target server.

## 12. Conclusion and next steps

- Qwen3-ASR-0.6B runs on CPU only, in real time for one call on a 6-core laptop, with live partial text
  and good accuracy in all three languages.
- The Python/PyTorch path needed int8 and dtype tricks to get there, and int8 cost accuracy on Indonesian.
- The **C runtime (antirez/qwen-asr + OpenBLAS) is the clear winner**: ~1.8x less CPU, ~1.8x lower latency,
  half the errors, at the price of ~1 GB more RAM. It is integrated as `ASR_ENGINE=qwen_cpp` behind the
  same interface, so switching is a config change.
- Whisper small is a good fallback when RAM is tight, but streams less efficiently.

Next steps, in order of expected impact:
1. Run several C workers per server behind a queue (architecture.md), and measure on a real server CPU.
2. Batch segments from different calls into one decode.
3. Try Q8_0 in a ggml runtime (transcribe.cpp / CrispASR) to cut RAM and CPU.
4. Send partials every 2 s and stop re-decoding unchanged audio.
5. Test on real 8 kHz call audio and a larger labelled set per language.
