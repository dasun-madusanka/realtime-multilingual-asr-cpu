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

## 3. Chunk size

## 4. Latency

| Language | Audio length | First text | Final after audio end |
|----------|--------------|------------|-----------------------|

## 5. CPU and memory

## 6. Accuracy

| File | Reference | Output | WER / CER |
|------|-----------|--------|-----------|

## 7. Concurrency test (measured)

| Streams | Avg first text | Avg final latency | CPU % | RAM |
|---------|----------------|-------------------|-------|-----|

First observation (zh_01, final-only mode, before startup warm-up was added): 1 stream got its final text 4.8 s after the audio ended. With 2 streams the second one got it after 9.3 s, because both calls share one model and decode one at a time.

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
