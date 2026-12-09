"""Run N call legs at once against the backend and measure what happens.

Each call streams a sample at real-time speed. While calls run, the server's
/metrics endpoint is polled for CPU and memory. Several concurrency levels
can be run one after another.

Examples:
    python loadtest/run_load_test.py --levels 1 2 3
    python loadtest/run_load_test.py --levels 2 --wav samples/en/en_01.wav --language en
"""
import argparse
import asyncio
import csv
import json
import statistics
import sys
import time
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.text_metrics import score  # noqa: E402

CHUNK_MS = 100
CHUNK_BYTES = 16000 * 2 * CHUNK_MS // 1000


@dataclass
class Sample:
    name: str
    language: str
    pcm: bytes
    reference: str | None

    @property
    def seconds(self) -> float:
        return len(self.pcm) / 32000


def load_sample(path: Path, language: str | None = None) -> Sample:
    with wave.open(str(path), "rb") as wav:
        if wav.getframerate() != 16000 or wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise SystemExit(f"{path} must be 16 kHz mono 16-bit PCM")
        pcm = wav.readframes(wav.getnframes())
    ref = path.with_suffix(".txt")
    return Sample(
        name=path.name,
        language=language or path.parent.name,
        pcm=pcm,
        reference=ref.read_text(encoding="utf-8").strip() if ref.exists() else None,
    )


async def run_call(url: str, sample: Sample, idx: int, delay: float) -> dict:
    await asyncio.sleep(delay)
    first_text = None
    partials = 0

    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "language": sample.language, "sample_rate": 16000}))
        await ws.recv()

        async def read_until_final() -> dict:
            nonlocal first_text, partials
            while True:
                msg = json.loads(await ws.recv())
                if msg["type"] == "partial":
                    partials += 1
                has_text = msg.get("stable") or msg.get("unstable") or msg.get("text")
                if msg["type"] in ("partial", "final") and has_text and first_text is None:
                    first_text = time.perf_counter()
                if msg["type"] in ("final", "error"):
                    return msg

        reader = asyncio.create_task(read_until_final())

        start = time.perf_counter()
        for i, offset in enumerate(range(0, len(sample.pcm), CHUNK_BYTES)):
            await ws.send(sample.pcm[offset:offset + CHUNK_BYTES])
            # Pace against the clock, not sleep(CHUNK_MS), so delays don't add up.
            await asyncio.sleep(max(0, start + (i + 1) * CHUNK_MS / 1000 - time.perf_counter()))
        audio_end = time.perf_counter()

        await ws.send(json.dumps({"type": "stop"}))
        msg = await reader

    done = time.perf_counter()
    row = {
        "stream": idx,
        "file": sample.name,
        "language": sample.language,
        "status": msg["type"],
        "audio_s": round(sample.seconds, 2),
        "first_text_ms": round((first_text - start) * 1000) if first_text else None,
        "final_after_end_ms": round((done - audio_end) * 1000),
        "partials": partials,
        "model_ms": msg.get("decode_ms"),
        "text": msg.get("text", msg.get("message", "")),
    }
    if sample.reference and msg["type"] == "final":
        metric, err = score(sample.reference, row["text"], sample.language)
        row["metric"], row["error_rate"] = metric, round(err.rate, 4)
    return row


class ServerMonitor:
    """Polls /metrics once a second and keeps the readings."""

    def __init__(self, base_url: str, interval: float = 1.0) -> None:
        self.url = base_url.rstrip("/") + "/metrics"
        self.interval = interval
        self.readings: list[tuple[float, dict]] = []
        self._task: asyncio.Task | None = None

    def _get(self) -> dict:
        with urllib.request.urlopen(self.url, timeout=5) as resp:
            return json.loads(resp.read())

    async def _poll(self) -> None:
        while True:
            try:
                self.readings.append((time.perf_counter(), await asyncio.to_thread(self._get)))
            except OSError:
                pass  # a missed reading is fine, the next one covers it
            await asyncio.sleep(self.interval)

    async def __aenter__(self):
        self.readings.append((time.perf_counter(), await asyncio.to_thread(self._get)))
        self._task = asyncio.create_task(self._poll())
        return self

    async def __aexit__(self, *exc):
        self._task.cancel()
        self.readings.append((time.perf_counter(), await asyncio.to_thread(self._get)))

    def summary(self) -> dict:
        (t0, first), (t1, last) = self.readings[0], self.readings[-1]
        cpus = first["logical_cpus"]
        # cores busy between each pair of readings
        busy = [
            (b["cpu_seconds"] - a["cpu_seconds"]) / (tb - ta)
            for (ta, a), (tb, b) in zip(self.readings, self.readings[1:])
            if tb > ta
        ]
        return {
            "cpu_seconds": last["cpu_seconds"] - first["cpu_seconds"],
            "avg_cores": (last["cpu_seconds"] - first["cpu_seconds"]) / (t1 - t0),
            "peak_cores": max(busy, default=0.0),
            "logical_cpus": cpus,
            "peak_rss_mb": max(r["rss_mb"] for _, r in self.readings),
        }


async def run_level(url: str, metrics_url: str, samples: list[Sample], streams: int, stagger: float) -> tuple[dict, list[dict]]:
    picks = [samples[i % len(samples)] for i in range(streams)]
    wall0 = time.perf_counter()
    async with ServerMonitor(metrics_url) as monitor:
        results = await asyncio.gather(
            *(run_call(url, s, i, i * stagger) for i, s in enumerate(picks)),
            return_exceptions=True,
        )
    wall = time.perf_counter() - wall0

    rows = []
    for i, r in enumerate(results):
        if isinstance(r, dict):
            rows.append({"streams": streams, **r})
        else:
            rows.append({"streams": streams, "stream": i, "file": picks[i].name, "status": f"failed: {r!r}"})

    ok = [r for r in rows if r.get("status") == "final"]
    res = monitor.summary()
    audio = sum(s.seconds for s in picks)

    def avg(key):
        vals = [r[key] for r in ok if r.get(key) is not None]
        return round(statistics.mean(vals)) if vals else None

    def worst(key):
        vals = [r[key] for r in ok if r.get(key) is not None]
        return max(vals) if vals else None

    rates = [r["error_rate"] for r in ok if "error_rate" in r]
    summary = {
        "streams": streams,
        "ok": len(ok),
        "failed": len(rows) - len(ok),
        "audio_s": round(audio, 1),
        "wall_s": round(wall, 1),
        "avg_first_text_ms": avg("first_text_ms"),
        "max_first_text_ms": worst("first_text_ms"),
        "avg_final_after_end_ms": avg("final_after_end_ms"),
        "max_final_after_end_ms": worst("final_after_end_ms"),
        "avg_error_rate": round(statistics.mean(rates), 4) if rates else None,
        "avg_cpu_pct": round(100 * res["avg_cores"] / res["logical_cpus"], 1),
        "peak_cpu_pct": round(100 * res["peak_cores"] / res["logical_cpus"], 1),
        "avg_cores_busy": round(res["avg_cores"], 2),
        "peak_rss_mb": res["peak_rss_mb"],
        # The sizing number: CPU time the server spent per second of call audio.
        "cpu_s_per_audio_s": round(res["cpu_seconds"] / audio, 2),
    }
    return summary, rows


def write_csv(path: Path, rows: list[dict]) -> None:
    fields = []
    for r in rows:
        fields += [k for k in r if k not in fields]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def to_markdown(summaries: list[dict]) -> str:
    cols = [
        ("streams", "Streams"), ("ok", "OK"), ("avg_first_text_ms", "Avg first text ms"),
        ("avg_final_after_end_ms", "Avg final after end ms"), ("max_final_after_end_ms", "Max final after end ms"),
        ("avg_error_rate", "Avg WER/CER"), ("avg_cpu_pct", "Avg CPU %"), ("peak_cpu_pct", "Peak CPU %"),
        ("peak_rss_mb", "Peak RAM MB"), ("cpu_s_per_audio_s", "CPU-s per audio-s"),
    ]
    lines = ["| " + " | ".join(c[1] for c in cols) + " |", "|" + "---|" * len(cols)]
    for s in summaries:
        lines.append("| " + " | ".join("-" if s[k] is None else str(s[k]) for k, _ in cols) + " |")
    return "\n".join(lines)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--levels", type=int, nargs="+", default=[1], help="concurrent streams to test, e.g. 1 2 3")
    parser.add_argument("--wav", nargs="*", help="WAV files to use (default: every sample with a reference)")
    parser.add_argument("--language", help="force a language for all --wav files")
    parser.add_argument("--url", default="ws://127.0.0.1:8000/ws/transcribe")
    parser.add_argument("--stagger-ms", type=int, default=250, help="delay between call starts")
    parser.add_argument("--cooldown", type=float, default=5.0, help="seconds to wait between levels")
    parser.add_argument("--out", default=str(ROOT / "loadtest" / "results"))
    args = parser.parse_args()

    if args.wav:
        samples = [load_sample(Path(p), args.language) for p in args.wav]
    else:
        samples = [load_sample(p) for p in sorted((ROOT / "samples").glob("*/*.wav")) if p.with_suffix(".txt").exists()]
    metrics_url = args.url.replace("ws://", "http://").replace("wss://", "https://").split("/ws/")[0]

    summaries, all_rows = [], []
    for n, streams in enumerate(args.levels):
        if n:
            await asyncio.sleep(args.cooldown)
        print(f"\n=== {streams} concurrent stream(s) ===")
        summary, rows = await run_level(args.url, metrics_url, samples, streams, args.stagger_ms / 1000)
        for r in rows:
            print(f"  #{r['stream']} {r.get('file')}: {r.get('status')}, first text {r.get('first_text_ms')} ms, "
                  f"final +{r.get('final_after_end_ms')} ms, {r.get('metric', '')} {r.get('error_rate', '')}")
        print(f"  CPU avg {summary['avg_cpu_pct']}% / peak {summary['peak_cpu_pct']}%, "
              f"RAM {summary['peak_rss_mb']} MB, {summary['cpu_s_per_audio_s']} CPU-s per audio-s")
        summaries.append(summary)
        all_rows += rows

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    write_csv(out / f"load_{stamp}_streams.csv", all_rows)
    write_csv(out / f"load_{stamp}_summary.csv", summaries)
    (out / f"load_{stamp}_summary.md").write_text(to_markdown(summaries) + "\n", encoding="utf-8")
    print("\n" + to_markdown(summaries))
    print(f"\nSaved results to {out}")


if __name__ == "__main__":
    asyncio.run(main())
