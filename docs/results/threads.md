Python int8 (`ASR_ENGINE=qwen`): thread scaling, measured 2026-12-09 with `scripts/benchmark_threads.py samples/id/id_01.wav --threads 1 2 4 6 --repeat 2`
(int8, one decode of the whole 11.6 s file, best of 2 runs).

| Threads | Wall time | RTF | CPU-s per audio-s | Speed-up vs 1 thread |
|---|---|---|---|---|
| 1 | 21.9 s | 1.88 | 1.86 | 1.0x |
| 2 | 15.3 s | 1.31 | 2.59 | 1.4x |
| 4 | 14.4 s | 1.24 | 4.82 | 1.5x |
| 6 | 14.6 s | 1.25 | 7.32 | 1.5x |

C runtime (`ASR_ENGINE=qwen_cpp`, antirez/qwen-asr + OpenBLAS, bf16 weights), measured 2026-12-09, same file and command:

| Threads | Wall time | RTF | CPU-s per audio-s | Speed-up vs 1 thread |
|---|---|---|---|---|
| 1 | 12.1 s | 1.04 | 1.03 | 1.0x |
| 2 | 9.7 s | 0.83 | 1.45 | 1.2x |
| 4 | 7.9 s | 0.68 | 2.04 | 1.5x |
| 6 | 8.7 s | 0.74 | 3.14 | 1.4x |

Alternative model, Whisper small (`ASR_ENGINE=whisper`, faster-whisper 1.2.1, CTranslate2 int8), same file and command:

| Threads | Wall time | RTF | CPU-s per audio-s | Speed-up vs 1 thread |
|---|---|---|---|---|
| 1 | 9.0 s | 0.77 | 0.77 | 1.0x |
| 2 | 6.3 s | 0.54 | 1.06 | 1.4x |
| 4 | 5.1 s | 0.44 | 1.74 | 1.8x |
| 6 | 5.4 s | 0.46 | 2.69 | 1.7x |

RAM after a decode: 343 MB.
