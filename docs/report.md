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

## 5. CPU and memory

## 6. Accuracy

| File | Reference | Output | WER / CER |
|------|-----------|--------|-----------|

## 7. Concurrency test (measured)

| Streams | Avg first text | Avg final latency | CPU % | RAM |
|---------|----------------|-------------------|-------|-----|

Early observation (zh_01, before live partials and startup warm-up were added): 1 stream got its final text 4.8 s after the audio ended. With 2 streams the second one got it after 9.3 s, because both calls share one model and decode one at a time.

## 8. Sizing estimate (estimated)

| Call legs | vCPU | RAM | Servers | Reason / assumption |
|-----------|------|-----|---------|---------------------|
| 50 | | | | |
| 100 | | | | |
| 200 | | | | |
| 500 | | | | |
| 1,000 | | | | |

## 9. C++ runtime investigation

## 10. Alternative model comparison

## 11. Limitations

## 12. Conclusion and next steps
