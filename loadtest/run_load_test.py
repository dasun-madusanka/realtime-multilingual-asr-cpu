"""Open N call legs at once, stream a WAV at real-time speed and record latency.

Example:
    python loadtest/run_load_test.py samples/en/en_01.wav --streams 4
"""
import argparse
import asyncio
import csv
import json
import time
import wave
from pathlib import Path

import websockets

CHUNK_MS = 100


def load_pcm(path: str) -> bytes:
    with wave.open(path, "rb") as wav:
        if wav.getframerate() != 16000 or wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise SystemExit(f"{path} must be 16 kHz mono 16-bit PCM")
        return wav.readframes(wav.getnframes())


async def run_call(url: str, pcm: bytes, language: str, idx: int) -> dict:
    chunk = 16000 * 2 * CHUNK_MS // 1000
    first_text = None
    partials = 0

    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "language": language, "sample_rate": 16000}))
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
        for i, offset in enumerate(range(0, len(pcm), chunk)):
            await ws.send(pcm[offset:offset + chunk])
            # Pace against the clock, not sleep(CHUNK_MS), so delays don't add up.
            await asyncio.sleep(max(0, start + (i + 1) * CHUNK_MS / 1000 - time.perf_counter()))
        audio_end = time.perf_counter()

        await ws.send(json.dumps({"type": "stop"}))
        msg = await reader

    done = time.perf_counter()
    return {
        "stream": idx,
        "status": msg["type"],
        "audio_s": round(len(pcm) / 32000, 2),
        "first_text_ms": round((first_text - start) * 1000) if first_text else None,
        "final_after_audio_end_ms": round((done - audio_end) * 1000),
        "partials": partials,
        "decodes": msg.get("decodes"),
        "decode_ms": msg.get("decode_ms"),
        "text": msg.get("text", msg.get("message", "")),
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("wav")
    parser.add_argument("--streams", type=int, default=1)
    parser.add_argument("--language", default="auto")
    parser.add_argument("--url", default="ws://127.0.0.1:8000/ws/transcribe")
    parser.add_argument("--out", default="loadtest/results")
    args = parser.parse_args()

    pcm = load_pcm(args.wav)
    results = await asyncio.gather(
        *(run_call(args.url, pcm, args.language, i) for i in range(args.streams)),
        return_exceptions=True,
    )

    rows = [r if isinstance(r, dict) else {"stream": i, "status": f"failed: {r}"}
            for i, r in enumerate(results)]
    for row in rows:
        print(row)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"load_{args.streams}streams_{int(time.time())}.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r}))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {path}")


if __name__ == "__main__":
    asyncio.run(main())
