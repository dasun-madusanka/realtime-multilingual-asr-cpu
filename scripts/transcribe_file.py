"""Transcribe WAV files directly with the ASR engine (no server, no streaming).

Used to check the model works and to get baseline speed and memory numbers.

Example:
    python scripts/transcribe_file.py samples/en/en_01.wav --language en
"""
import argparse
import os
import sys
import time
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.asr.factory import create_engine  # noqa: E402
from app.audio import read_wav  # noqa: E402
from app.config import Settings  # noqa: E402


def rss_mb() -> float:
    return psutil.Process().memory_info().rss / 1024**2


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+")
    parser.add_argument("--language", default="auto", choices=["auto", "en", "zh", "id"])
    parser.add_argument("--engine", default="qwen")
    parser.add_argument("--threads", type=int, default=None)
    parser.add_argument("--precision", choices=["int8", "float32", "bfloat16"], default=None)
    parser.add_argument("--repeat", type=int, default=1, help="runs per file")
    args = parser.parse_args()

    os.environ["ASR_ENGINE"] = args.engine
    if args.threads:
        os.environ["CPU_THREADS"] = str(args.threads)
    if args.precision:
        os.environ["PRECISION"] = args.precision
    settings = Settings()

    before = rss_mb()
    t0 = time.perf_counter()
    engine = create_engine(settings)
    print(f"engine={engine.name} precision={settings.precision} threads={settings.cpu_threads}")
    print(f"load time: {time.perf_counter() - t0:.1f}s, model memory: ~{rss_mb() - before:.0f} MB\n")

    # The engine already warms itself up while loading, so these numbers
    # are steady-state speed, not first-call speed.
    for path in args.files:
        info = read_wav(Path(path).read_bytes())
        print(path)

        for run in range(args.repeat):
            t0 = time.perf_counter()
            result = engine.transcribe(info.pcm, args.language)
            took = time.perf_counter() - t0
            # RTF < 1 means faster than real time.
            print(f"  run {run + 1}: audio {info.duration:.1f}s  processing {took:.2f}s  RTF {took / info.duration:.2f}")

        print(f"  language: {result.language}")
        print(f"  text: {result.text}\n")

    print(f"process memory after run: ~{rss_mb():.0f} MB")


if __name__ == "__main__":
    main()
