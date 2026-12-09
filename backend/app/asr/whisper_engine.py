"""Alternative model: Whisper through faster-whisper (CTranslate2, int8 on CPU).

Used to compare against Qwen3-ASR with the same segmenter, server and scripts.
Model size comes from WHISPER_MODEL (tiny, base, small, medium, ...).
"""
import logging
import threading
import time

from app.asr.base import ASREngine, Transcript
from app.asr.qwen_engine import MIN_SAMPLES
from app.audio import pcm16_to_float32
from app.config import Settings

log = logging.getLogger(__name__)


class WhisperEngine(ASREngine):
    name = "whisper"

    def __init__(self, settings: Settings) -> None:
        from faster_whisper import WhisperModel

        started = time.perf_counter()
        self.model = WhisperModel(
            settings.whisper_model,
            device="cpu",
            compute_type="int8",
            cpu_threads=settings.cpu_threads,
        )
        self._lock = threading.Lock()
        log.info("Whisper %s ready in %.1fs", settings.whisper_model, time.perf_counter() - started)

    def transcribe(self, pcm: bytes, language: str = "auto") -> Transcript:
        audio = pcm16_to_float32(pcm)
        if len(audio) < MIN_SAMPLES:
            return Transcript(text="", language=language)

        with self._lock:
            segments, info = self.model.transcribe(
                audio,
                language=None if language == "auto" else language,
                beam_size=1,  # greedy, same as Qwen here
                condition_on_previous_text=False,
            )
            text = " ".join(s.text.strip() for s in segments)
        return Transcript(text=text, language=info.language)
