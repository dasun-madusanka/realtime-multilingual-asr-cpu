# Report

## 1. Test machine

| Item | Value |
|------|-------|
| CPU | AMD Ryzen 5 5500U (6 cores / 12 threads) |
| RAM | 8 GB |
| OS | Windows 11 |
| Model | Qwen3-ASR-0.6B |
| Runtime | `qwen-asr` 0.0.6 (Transformers 4.57.6 backend), PyTorch 2.15.0 CPU, Python 3.12 |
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
workers = vCPU / threads per worker            (one model process each, ~1.3 GB)
RAM     = workers x 1.3 GB + 4 GB per server
servers = max(vCPU / 32, RAM / 60 GB)          (32 vCPU / 64 GB servers)
```

**A. Based on this laptop's measurements**: 3.2 CPU-s per audio-s (1.86 for a single-thread decode x
1.74 streaming overhead, both measured), 2 threads per worker, speech 100% of the time (worst case).

| Call legs | Estimated vCPU | Estimated RAM | Estimated servers | Reason / assumption |
|---|---|---|---|---|
| 50 | 208 | 161 GB | 7 | 3.2 cores per call + 30% headroom; CPU-bound |
| 100 | 416 | 317 GB | 13 | scales linearly, calls are independent |
| 200 | 832 | 633 GB | 26 | " |
| 500 | 2,080 | 1,581 GB | 65 | " |
| 1,000 | 4,160 | 3,161 GB | 130 | " |

**B. Optimised setup** (each assumption marked, none measured here):

| Call legs | Estimated vCPU | Estimated RAM | Estimated servers | Reason / assumption |
|---|---|---|---|---|
| 50 | 39 | 34 GB | 2 | 1.0 CPU-s per audio-s, speech 60% of call time |
| 100 | 78 | 62 GB | 3 | " |
| 200 | 156 | 120 GB | 5 | " |
| 500 | 390 | 300 GB | 13 | " |
| 1,000 | 780 | 596 GB | 25 | " |

How B gets from 3.2 to 1.0 CPU-s per audio-s (assumptions):
- **Server CPU with AVX-512 VNNI or AMX** runs int8 maths ~1.5–2x faster per core than this laptop's AVX2.
- **Partials every 2 s instead of 1 s**: streaming overhead drops from ~1.7x towards ~1.3x.
- **Batching**: decoding segments from several calls in one `generate` call (the package supports
  batches) reads the weights once for all of them. This is usually the biggest win for many calls.
- **Speech 60% of call time**: one call leg carries one person's voice, and the segmenter already skips
  silence, so the CPU isn't used while that person listens.

Reasoning notes:
- The rate is per call, so the estimate is linear. Real systems get slightly better per call at scale
  (batching, statistical multiplexing of silence) and the headroom covers peaks.
- RAM is never the limit: workers cost ~1.3 GB each, and servers run out of CPU first.
- The first thing to measure on a real server is the same thread-scaling table and the load test with
  several workers. The CPU-s per audio-s number from that run replaces the 3.2 / 1.0 above.

## 9. C++ runtime investigation

## 10. Alternative model comparison

## 11. Limitations

## 12. Conclusion and next steps
