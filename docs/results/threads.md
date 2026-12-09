Thread scaling, measured 2026-12-09 with `scripts/benchmark_threads.py samples/id/id_01.wav --threads 1 2 4 6 --repeat 2`
(int8, one decode of the whole 11.6 s file, best of 2 runs).

| Threads | Wall time | RTF | CPU-s per audio-s | Speed-up vs 1 thread |
|---|---|---|---|---|
| 1 | 21.9 s | 1.88 | 1.86 | 1.0x |
| 2 | 15.3 s | 1.31 | 2.59 | 1.4x |
| 4 | 14.4 s | 1.24 | 4.82 | 1.5x |
| 6 | 14.6 s | 1.25 | 7.32 | 1.5x |
