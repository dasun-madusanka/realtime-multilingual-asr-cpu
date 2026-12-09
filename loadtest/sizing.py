"""Turn load-test measurements into a rough server estimate for N call legs.

The main input is CPU-seconds per audio-second: how much CPU time the server
spent for each second of call audio (from run_load_test.py). If one call
needs 2.5 CPU-seconds every second, it keeps 2.5 cores busy for as long as
it lasts, so N calls need about N x 2.5 cores.

Everything here is an estimate. The inputs are printed with the table so the
reasoning can be checked and re-run with other numbers.

Example:
    python loadtest/sizing.py --cpu-per-audio 2.6 --rss-mb 1300
"""
import argparse
import math

CALL_LEGS = [50, 100, 200, 500, 1000]


def estimate(calls: int, args) -> dict:
    cores = calls * args.cpu_per_audio * args.speech_ratio * (1 + args.headroom)
    vcpu = math.ceil(cores)
    # One model per worker process. Each worker runs one decode at a time,
    # so workers x threads should cover the cores we need.
    workers = math.ceil(vcpu / args.threads_per_worker)
    ram_gb = workers * args.rss_mb / 1024
    # Weights loaded with mmap are shared by all workers on a server, so they
    # count once per server, like the OS reserve.
    per_server = args.reserved_ram_gb + args.shared_ram_gb
    by_cpu = math.ceil(vcpu / args.server_vcpu)
    by_ram = math.ceil(ram_gb / (args.server_ram_gb - per_server))
    servers = max(by_cpu, by_ram, 1)
    return {
        "calls": calls,
        "vcpu": vcpu,
        "workers": workers,
        "ram_gb": math.ceil(ram_gb + servers * per_server),
        "servers": servers,
        "limit": "CPU" if by_cpu >= by_ram else "RAM",
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--cpu-per-audio", type=float, required=True,
                   help="measured CPU-seconds per audio-second for one call")
    p.add_argument("--rss-mb", type=float, required=True, help="private RAM of one model process")
    p.add_argument("--shared-ram-gb", type=float, default=0,
                   help="model memory shared by all workers on a server (mmap'd weights)")
    p.add_argument("--speech-ratio", type=float, default=1.0,
                   help="share of call time with speech; silence is skipped (1.0 = worst case)")
    p.add_argument("--headroom", type=float, default=0.3, help="spare capacity for peaks")
    p.add_argument("--threads-per-worker", type=int, default=4)
    p.add_argument("--server-vcpu", type=int, default=32)
    p.add_argument("--server-ram-gb", type=int, default=64)
    p.add_argument("--reserved-ram-gb", type=float, default=4, help="OS and other services per server")
    p.add_argument("--label", default="Estimate")
    args = p.parse_args()

    print(f"**{args.label}**\n")
    print(f"Inputs: {args.cpu_per_audio} CPU-s per audio-s, {args.rss_mb:.0f} MB per model process, "
          f"{args.shared_ram_gb:g} GB shared per server, speech {args.speech_ratio:.0%} of call time, {args.headroom:.0%} headroom, "
          f"{args.threads_per_worker} threads per worker, servers with "
          f"{args.server_vcpu} vCPU / {args.server_ram_gb} GB RAM.\n")
    print("| Call legs | Estimated vCPU | Estimated RAM | Model workers | Estimated servers | Limited by |")
    print("|---|---|---|---|---|---|")
    for n in CALL_LEGS:
        e = estimate(n, args)
        print(f"| {n:,} | {e['vcpu']:,} | {e['ram_gb']:,} GB | {e['workers']:,} | {e['servers']:,} | {e['limit']} |")


if __name__ == "__main__":
    main()
