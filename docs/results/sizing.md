Generated with loadtest/sizing.py. All values are estimates.

Commands:

    python loadtest/sizing.py --cpu-per-audio 3.2 --rss-mb 1300 --threads-per-worker 2
    python loadtest/sizing.py --cpu-per-audio 1.0 --rss-mb 1300 --threads-per-worker 2 --speech-ratio 0.6

**A. Measured basis (this laptop's per-core speed)**

Inputs: 3.2 CPU-s per audio-s, 1300 MB per model process, speech 100% of call time, 30% headroom, 2 threads per worker, servers with 32 vCPU / 64 GB RAM.

| Call legs | Estimated vCPU | Estimated RAM | Model workers | Estimated servers | Limited by |
|---|---|---|---|---|---|
| 50 | 208 | 161 GB | 104 | 7 | CPU |
| 100 | 416 | 317 GB | 208 | 13 | CPU |
| 200 | 832 | 633 GB | 416 | 26 | CPU |
| 500 | 2,080 | 1,581 GB | 1,040 | 65 | CPU |
| 1,000 | 4,160 | 3,161 GB | 2,080 | 130 | CPU |

**B. Optimised (assumptions in report)**

Inputs: 1.0 CPU-s per audio-s, 1300 MB per model process, speech 60% of call time, 30% headroom, 2 threads per worker, servers with 32 vCPU / 64 GB RAM.

| Call legs | Estimated vCPU | Estimated RAM | Model workers | Estimated servers | Limited by |
|---|---|---|---|---|---|
| 50 | 39 | 34 GB | 20 | 2 | CPU |
| 100 | 78 | 62 GB | 39 | 3 | CPU |
| 200 | 156 | 120 GB | 78 | 5 | CPU |
| 500 | 390 | 300 GB | 195 | 13 | CPU |
| 1,000 | 780 | 596 GB | 390 | 25 | CPU |
