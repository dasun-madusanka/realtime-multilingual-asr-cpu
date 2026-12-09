"""Splits a live audio stream into segments at pauses.

Decoding the whole call again every time new audio arrives gets slower and
slower as the call grows. Instead the audio is cut into short segments:
the current segment is re-decoded for partial results, and once it ends
(a pause, or it gets too long) its text is fixed and never decoded again.
"""
from dataclasses import dataclass

import numpy as np

from app.audio import pcm16_to_float32

FRAME_MS = 20
FRAME_BYTES = 16000 * 2 * FRAME_MS // 1000  # 640
# Quiet audio kept before speech. 300 ms was too short: on id_01 it turned
# "satelit" into "saat lid", with ~0.8 s the first word came out right.
PRE_ROLL_MS = 1000
CUT_SEARCH_MS = 1500  # on a forced cut, look this far back for the quietest spot


@dataclass
class SegmenterConfig:
    silence_rms: float = 0.01      # below this a 20 ms frame counts as silence
    min_silence_ms: int = 600      # pause length that ends a segment
    min_segment_ms: int = 1000     # don't cut before this much audio
    max_segment_ms: int = 8000     # force a cut so decodes stay short


class Segmenter:
    def __init__(self, config: SegmenterConfig | None = None) -> None:
        self.config = config or SegmenterConfig()
        self.buffer = bytearray()   # audio of the current, unfinished segment
        self._rms: list[float] = [] # loudness of each 20 ms frame in buffer
        self._pending = bytearray() # leftover bytes smaller than one frame

    @property
    def duration_ms(self) -> int:
        return len(self._rms) * FRAME_MS

    @property
    def has_speech(self) -> bool:
        return any(r >= self.config.silence_rms for r in self._rms)

    def add(self, chunk: bytes) -> list[bytes]:
        """Add audio. Returns any segments that were completed by it."""
        done = []
        self._pending.extend(chunk)

        while len(self._pending) >= FRAME_BYTES:
            frame = bytes(self._pending[:FRAME_BYTES])
            del self._pending[:FRAME_BYTES]
            self.buffer.extend(frame)
            self._rms.append(float(np.sqrt(np.mean(pcm16_to_float32(frame) ** 2))))

            if not self.has_speech:
                # Only silence so far: keep a short lead-in, drop the rest,
                # so we never spend CPU decoding long quiet stretches.
                self._keep_last(PRE_ROLL_MS // FRAME_MS)
                continue

            if self.duration_ms >= self.config.max_segment_ms:
                done.append(self._cut_at_quietest())
            elif self._pause_ended():
                done.append(self._cut(len(self._rms)))

        return done

    def flush(self) -> bytes:
        """End the current segment and return all of its audio."""
        segment = bytes(self.buffer + self._pending)
        self.buffer.clear()
        self._rms.clear()
        self._pending.clear()
        return segment

    def _pause_ended(self) -> bool:
        need = self.config.min_silence_ms // FRAME_MS
        tail = self._rms[-need:]
        return (
            self.duration_ms >= self.config.min_segment_ms
            and len(tail) == need
            and all(r < self.config.silence_rms for r in tail)
        )

    def _cut_at_quietest(self) -> bytes:
        # Nobody paused for long enough. Cutting exactly at the limit could
        # split a word, so cut at the quietest frame near the end instead.
        window = CUT_SEARCH_MS // FRAME_MS
        start = max(1, len(self._rms) - window)
        quietest = start + int(np.argmin(self._rms[start:]))
        return self._cut(quietest)

    def _cut(self, frames: int) -> bytes:
        segment = bytes(self.buffer[:frames * FRAME_BYTES])
        del self.buffer[:frames * FRAME_BYTES]
        del self._rms[:frames]
        return segment

    def _keep_last(self, frames: int) -> None:
        if len(self._rms) > frames:
            drop = len(self._rms) - frames
            del self.buffer[:drop * FRAME_BYTES]
            del self._rms[:drop]
