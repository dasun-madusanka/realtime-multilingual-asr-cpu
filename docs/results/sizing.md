Generated with loadtest/sizing.py. All values are estimates; inputs are explained in docs/report.md section 8.

Commands:

    python loadtest/sizing.py --cpu-per-audio 4.5 --rss-mb 1300 --threads-per-worker 2
    python loadtest/sizing.py --cpu-per-audio 3.3 --rss-mb 1024 --shared-ram-gb 1.8 --threads-per-worker 2
    python loadtest/sizing.py --cpu-per-audio 1.0 --rss-mb 1024 --shared-ram-gb 1.8 --threads-per-worker 2 --speech-ratio 0.6

**A. Python int8, measured basis (this laptop)**

Inputs: 4.5 CPU-s per audio-s, 1300 MB per model process, 0 GB shared per server, speech 100% of call time, 30% headroom, 2 threads per worker, servers with 32 vCPU / 64 GB RAM.

| Call legs | Estimated vCPU | Estimated RAM | Model workers | Estimated servers | Limited by |
|---|---|---|---|---|---|
| 50 | 293 | 227 GB | 147 | 10 | CPU |
| 100 | 585 | 448 GB | 293 | 19 | CPU |
| 200 | 1,170 | 891 GB | 585 | 37 | CPU |
| 500 | 2,925 | 2,226 GB | 1,463 | 92 | CPU |
| 1,000 | 5,850 | 4,446 GB | 2,925 | 183 | CPU |

**C. C runtime (bf16), measured basis (this laptop)**

Inputs: 3.3 CPU-s per audio-s, 1024 MB per model process, 1.8 GB shared per server, speech 100% of call time, 30% headroom, 2 threads per worker, servers with 32 vCPU / 64 GB RAM.

| Call legs | Estimated vCPU | Estimated RAM | Model workers | Estimated servers | Limited by |
|---|---|---|---|---|---|
| 50 | 215 | 149 GB | 108 | 7 | CPU |
| 100 | 429 | 297 GB | 215 | 14 | CPU |
| 200 | 858 | 586 GB | 429 | 27 | CPU |
| 500 | 2,145 | 1,468 GB | 1,073 | 68 | CPU |
| 1,000 | 4,290 | 2,928 GB | 2,145 | 135 | CPU |

**B. Optimised C runtime (assumptions in report)**

Inputs: 1.0 CPU-s per audio-s, 1024 MB per model process, 1.8 GB shared per server, speech 60% of call time, 30% headroom, 2 threads per worker, servers with 32 vCPU / 64 GB RAM.

| Call legs | Estimated vCPU | Estimated RAM | Model workers | Estimated servers | Limited by |
|---|---|---|---|---|---|
| 50 | 39 | 32 GB | 20 | 2 | CPU |
| 100 | 78 | 57 GB | 39 | 3 | CPU |
| 200 | 156 | 107 GB | 78 | 5 | CPU |
| 500 | 390 | 271 GB | 195 | 13 | CPU |
| 1,000 | 780 | 535 GB | 390 | 25 | CPU |
