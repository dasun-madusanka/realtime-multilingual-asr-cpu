import asyncio
import time
import uuid

from app.asr.base import ASREngine
from app.config import settings

BYTES_PER_SECOND = settings.sample_rate * settings.sample_width * settings.channels


class CallSession:
    """One audio stream = one call leg."""

    def __init__(self, language: str, engine: ASREngine) -> None:
        self.call_id = uuid.uuid4().hex[:8]
        self.language = language
        self.engine = engine
        self.buffer = bytearray()
        self.started_at = time.perf_counter()
        self.first_text_at: float | None = None

    @property
    def audio_seconds(self) -> float:
        return len(self.buffer) / BYTES_PER_SECOND

    async def add_chunk(self, chunk: bytes) -> dict | None:
        self.buffer.extend(chunk)
        # TODO: decide when to run partial decoding (step 3).
        return None

    async def finish(self) -> dict:
        t0 = time.perf_counter()
        # Inference is CPU-bound, keep it off the event loop.
        result = await asyncio.to_thread(self.engine.transcribe, bytes(self.buffer), self.language)
        now = time.perf_counter()

        return {
            "type": "final",
            "text": result.text,
            "language": result.language,
            "audio_seconds": round(self.audio_seconds, 2),
            "processing_ms": round((now - t0) * 1000),
            "total_ms": round((now - self.started_at) * 1000),
        }
