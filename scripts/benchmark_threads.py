"""How does decode speed change with the number of CPU threads?

More threads make one decode faster, but rarely in proportion. For sizing
what matters is CPU time per second of audio: with poor scaling it is cheaper
to run several workers with few threads each than one worker with many.

Example:
    python scripts/benchmark_threads.py samples/id/id_01.wav --threads 1 2 4 6
"""
import argparse
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.asr.factory import create_engine  # noqa: E402
from app.audio import read_wav  # noqa: E402
from app.config import Settings  # noqa: E402


def cpu_seconds(proc: psutil.Process) -> float:
    t = proc.cpu_times()
    return t.user + t.system


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("wav")
    parser.add_argument("--language", default=None, help="default: the sample's folder name")
    parser.add_argument("--threads", type=int, nargs="+", default=[1, 2, 4, 6])
    parser.add_argument("--repeat", type=int, default=2)
    args = parser.parse_args()

    os.environ.setdefault("ASR_ENGINE", "qwen")
    settings = Settings()
    path = Path(args.wav)
    info = read_wav(path.read_bytes())
    language = args.language or path.parent.name

    print(f"{settings.asr_engine}, {path.name}: {info.duration:.1f}s of audio\n")
    print("| Threads | Wall time | RTF | CPU-s per audio-s | Speed-up vs 1 thread |")
    print("|---|---|---|---|---|")
    base = None
    engine = None
    for n in args.threads:
        if settings.asr_engine in ("qwen_cpp", "whisper"):
            # these pick their thread count at start, so load one per run
            if engine:
                engine.close()
            engine = create_engine(replace(settings, cpu_threads=n))
            worker = getattr(engine, "_proc", None)
            proc = psutil.Process(worker.pid if worker else None)
        else:
            import torch
            engine = engine or create_engine(settings)
            proc = psutil.Process()
            torch.set_num_threads(n)
        engine.transcribe(info.pcm[:32000], language)  # settle the new thread pool

        walls, cpus = [], []
        for _ in range(args.repeat):
            c0, t0 = cpu_seconds(proc), time.perf_counter()
            engine.transcribe(info.pcm, language)
            walls.append(time.perf_counter() - t0)
            cpus.append(cpu_seconds(proc) - c0)

        wall = min(walls)  # best run: least disturbed by other programs
        cpu = cpus[walls.index(wall)]
        base = base or wall
        print(f"| {n} | {wall:.1f} s | {wall / info.duration:.2f} | {cpu / info.duration:.2f} | {base / wall:.1f}x |",
              flush=True)
    engine.close()


if __name__ == "__main__":
    main()
