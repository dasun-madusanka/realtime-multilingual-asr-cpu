import asyncio
import logging
import time
import uuid
from collections import Counter
from typing import Awaitable, Callable

from app.asr.base import ASREngine
from app.segmenter import Segmenter, SegmenterConfig

log = logging.getLogger(__name__)

BYTES_PER_SECOND = 16000 * 2
Send = Callable[[dict], Awaitable[None]]


def is_cjk(ch: str) -> bool:
    return "　" <= ch <= "鿿" or "＀" <= ch <= "￯"


def join_text(parts: list[str]) -> str:
    """Join segment texts. Chinese has no spaces between words, others do."""
    out = ""
    for part in (p.strip() for p in parts):
        if not part:
            continue
        if out and not (is_cjk(out[-1]) or is_cjk(part[0])):
            out += " "
        out += part
    return out


def ms(seconds: float) -> int:
    return round(seconds * 1000)


class CallSession:
    """One audio stream = one call leg.

    Audio is cut into segments at pauses (see segmenter.py). A background
    worker decodes them one at a time and pushes results with `send`:
      - finished segments become stable text that never changes again
      - the segment still in progress is re-decoded for a partial result
    """

    def __init__(
        self,
        language: str,
        engine: ASREngine,
        send: Send,
        partial_interval_ms: int = 1000,
        segmenter_config: SegmenterConfig | None = None,
    ) -> None:
        self.call_id = uuid.uuid4().hex[:8]
        self.language = language
        self.engine = engine
        self.send = send
        self.partial_interval_ms = partial_interval_ms
        self.segmenter = Segmenter(segmenter_config)

        self.stable: list[str] = []
        self.languages: list[str] = []
        self._closed: list[bytes] = []          # finished segments waiting to be decoded
        self._partial_len = 0                   # bytes of current segment last decoded
        self._partial_text = ""
        self._worker: asyncio.Task | None = None
        self._finishing = False

        self.audio_bytes = 0
        self.first_audio_at: float | None = None
        self.first_text_at: float | None = None
        self.decode_count = 0
        self.decode_seconds = 0.0

    @property
    def audio_seconds(self) -> float:
        return self.audio_bytes / BYTES_PER_SECOND

    def add_chunk(self, chunk: bytes) -> None:
        if self.first_audio_at is None:
            self.first_audio_at = time.perf_counter()
        self.audio_bytes += len(chunk)
        self._closed.extend(self.segmenter.add(chunk))
        self._kick()

    async def finish(self) -> dict:
        """Called on stop: decode what's left and return the final result."""
        stop_at = time.perf_counter()
        self._finishing = True
        if self.segmenter.has_speech:
            self._closed.append(self.segmenter.flush())
        self._kick()
        if self._worker:
            await self._worker

        now = time.perf_counter()
        start = self.first_audio_at or stop_at
        return {
            "type": "final",
            "text": join_text(self.stable),
            "language": Counter(self.languages).most_common(1)[0][0] if self.languages else None,
            "audio_seconds": round(self.audio_seconds, 2),
            "first_text_ms": ms(self.first_text_at - start) if self.first_text_at else None,
            "final_ms": ms(now - stop_at),
            "total_ms": ms(now - start),
            "decodes": self.decode_count,
            "decode_ms": ms(self.decode_seconds),
        }

    async def drain(self) -> None:
        """Wait until the worker has nothing left to do."""
        while self._worker and not self._worker.done():
            await self._worker

    def cancel(self) -> None:
        if self._worker and not self._worker.done():
            self._worker.cancel()

    def _kick(self) -> None:
        if self._worker is None or self._worker.done():
            if self._has_work():
                self._worker = asyncio.create_task(self._run())

    def _has_work(self) -> bool:
        if self._closed:
            return True
        if self._finishing or not self.segmenter.has_speech:
            return False
        new_ms = (len(self.segmenter.buffer) - self._partial_len) * 1000 // BYTES_PER_SECOND
        return new_ms >= self.partial_interval_ms

    async def _run(self) -> None:
        try:
            while self._has_work():
                if self._closed:
                    segment = self._closed.pop(0)
                    if len(segment) == self._partial_len:
                        text = self._partial_text  # already decoded this exact audio
                    else:
                        text = await self._decode(segment)
                    self.stable.append(text)
                    self._partial_len, self._partial_text = 0, ""
                else:
                    snapshot = bytes(self.segmenter.buffer)
                    self._partial_text = await self._decode(snapshot)
                    self._partial_len = len(snapshot)

                if not self._finishing:
                    await self._send_partial()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("call %s: decode failed", self.call_id)
            await self._safe_send({"type": "error", "message": "Speech recognition failed"})

    async def _decode(self, pcm: bytes) -> str:
        t0 = time.perf_counter()
        # Inference is CPU-bound, keep it off the event loop.
        # Earlier text is not passed as context: tried it, and the model
        # repeated the context in its output (see docs/report.md).
        result = await asyncio.to_thread(self.engine.transcribe, pcm, self.language)
        took = time.perf_counter() - t0
        log.debug("call %s: decoded %.1fs audio in %.1fs -> %r",
                  self.call_id, len(pcm) / BYTES_PER_SECOND, took, result.text)
        self.decode_seconds += took
        self.decode_count += 1
        if result.language:
            self.languages.append(result.language)
        if result.text and self.first_text_at is None:
            self.first_text_at = time.perf_counter()
        return result.text

    async def _send_partial(self) -> None:
        # Don't echo the in-progress text if that segment has since been closed.
        unstable = self._partial_text if self._partial_len else ""
        await self._safe_send({
            "type": "partial",
            "stable": join_text(self.stable),
            "unstable": unstable,
            "audio_seconds": round(self.audio_seconds, 2),
        })

    async def _safe_send(self, message: dict) -> None:
        try:
            await self.send(message)
        except Exception:
            log.info("call %s: client gone, dropping %s", self.call_id, message["type"])
