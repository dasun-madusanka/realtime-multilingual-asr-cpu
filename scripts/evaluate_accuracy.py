"""Score transcripts against the reference text in samples/.

Each WAV needs a .txt next to it with what is actually said. Two modes:
  offline    the whole file in one decode (best case for the model)
  streaming  cut into segments the same way the live server does, so this
             is the accuracy a caller actually gets

Example:
    python scripts/evaluate_accuracy.py
    python scripts/evaluate_accuracy.py --modes streaming --out docs/results
"""
import argparse
import csv
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.asr.factory import create_engine  # noqa: E402
from app.audio import read_wav  # noqa: E402
from app.config import Settings  # noqa: E402
from app.segmenter import Segmenter, SegmenterConfig  # noqa: E402
from app.session import join_text  # noqa: E402
from app.text_metrics import score  # noqa: E402


def find_samples(folder: Path) -> list[tuple[str, Path, str]]:
    samples = []
    for wav in sorted(folder.glob("*/*.wav")):
        ref = wav.with_suffix(".txt")
        if ref.exists():
            samples.append((wav.parent.name, wav, ref.read_text(encoding="utf-8").strip()))
        else:
            print(f"skipping {wav.name}: no reference {ref.name}")
    return samples


def transcribe_streaming(engine, pcm: bytes, language: str, settings: Settings) -> str:
    seg = Segmenter(SegmenterConfig(
        silence_rms=settings.silence_rms,
        min_silence_ms=settings.min_silence_ms,
        max_segment_ms=settings.max_segment_ms,
    ))
    pieces = []
    for i in range(0, len(pcm), 3200):  # same 100 ms chunks as the browser
        pieces += seg.add(pcm[i:i + 3200])
    if seg.has_speech:
        pieces.append(seg.flush())
    return join_text([engine.transcribe(p, language).text for p in pieces])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", default=str(ROOT / "samples"))
    parser.add_argument("--modes", nargs="+", default=["offline", "streaming"],
                        choices=["offline", "streaming"])
    parser.add_argument("--out", default=None, help="folder for <name>.csv / <name>.md")
    parser.add_argument("--name", default="accuracy", help="file name, e.g. accuracy_whisper")
    args = parser.parse_args()

    os.environ.setdefault("ASR_ENGINE", "qwen")
    settings = Settings()
    engine = create_engine(settings)

    rows = []
    for language, wav_path, reference in find_samples(Path(args.samples)):
        info = read_wav(wav_path.read_bytes())
        for mode in args.modes:
            t0 = time.perf_counter()
            if mode == "offline":
                text = engine.transcribe(info.pcm, language).text
            else:
                text = transcribe_streaming(engine, info.pcm, language, settings)
            took = time.perf_counter() - t0

            metric, err = score(reference, text, language)
            rows.append({
                "file": wav_path.name,
                "language": language,
                "mode": mode,
                "metric": metric,
                "errors": err.errors,
                "total": err.total,
                "rate": round(err.rate, 4),
                "audio_s": round(info.duration, 2),
                "rtf": round(took / info.duration, 2),
                "reference": reference,
                "output": text,
            })
            print(f"{wav_path.name:10s} {mode:9s} {metric} {err.rate:6.1%}  ({err.errors}/{err.total})  {text}")

    print_summary(rows)
    if args.out:
        save(rows, Path(args.out), args.name, settings.asr_engine)


def print_summary(rows: list[dict]) -> None:
    print("\nOverall (errors / reference words or characters):")
    for mode in sorted({r["mode"] for r in rows}):
        for metric in ("WER", "CER"):
            sel = [r for r in rows if r["mode"] == mode and r["metric"] == metric]
            if sel:
                errors = sum(r["errors"] for r in sel)
                total = sum(r["total"] for r in sel)
                print(f"  {mode:9s} {metric}: {errors / total:6.1%}  ({errors}/{total}, {len(sel)} files)")


def save(rows: list[dict], out: Path, name: str, engine: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with (out / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        f"Engine: `{engine}`",
        "",
        "| File | Mode | Metric | Error rate | Errors / total | RTF | Output |",
        "|------|------|--------|-----------|----------------|-----|--------|",
    ]
    for r in rows:
        lines.append(f"| {r['file']} | {r['mode']} | {r['metric']} | {r['rate']:.1%} "
                     f"| {r['errors']}/{r['total']} | {r['rtf']} | {r['output']} |")
    (out / f"{name}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved {out / name}.csv and .md")


if __name__ == "__main__":
    main()
