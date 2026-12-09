"""Qwen3-ASR through the C runtime (antirez/qwen-asr), see runtimes/qwen-asr-c.

The worker is a separate process that keeps the model loaded. We send it
PCM over stdin and read one line of text back. Pure C + OpenBLAS with the
original bf16 weights, so no int8 accuracy loss.
"""
import logging
import os
import subprocess
import threading
import time
from pathlib import Path

from app.asr.base import ASREngine, Transcript
from app.asr.qwen_engine import LANGUAGE_NAMES, MIN_SAMPLES
from app.config import Settings

log = logging.getLogger(__name__)


class WorkerError(RuntimeError):
    pass


class QwenCppEngine(ASREngine):
    name = "qwen-cpp"

    def __init__(self, settings: Settings) -> None:
        worker = Path(settings.cpp_worker)
        if not worker.exists():
            raise FileNotFoundError(f"{worker} not found, run runtimes/qwen-asr-c/build.ps1 first")

        started = time.perf_counter()
        self._proc = subprocess.Popen(
            [str(worker), settings.model_dir, str(settings.cpu_threads)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            # OpenBLAS starts its own threads unless told otherwise
            env={**os.environ, "OPENBLAS_NUM_THREADS": str(settings.cpu_threads)},
        )
        self._lock = threading.Lock()
        if self._read_line() != "READY":
            raise WorkerError("C worker did not start, check the model path")
        log.info("C runtime ready in %.1fs (%d threads)", time.perf_counter() - started, settings.cpu_threads)

    def transcribe(self, pcm: bytes, language: str = "auto") -> Transcript:
        n = len(pcm) // 2
        if n < MIN_SAMPLES:
            return Transcript(text="", language=language)

        name = LANGUAGE_NAMES.get(language, "auto")
        with self._lock:
            if self._proc.poll() is not None:
                raise WorkerError(f"C worker exited with code {self._proc.returncode}")
            self._proc.stdin.write(f"{name} {n}\n".encode() + pcm[: n * 2])
            self._proc.stdin.flush()
            line = self._read_line()

        status, _, text = line.partition(" ")
        if status != "OK":
            raise WorkerError(text or "no reply from C worker")
        return Transcript(text=text.strip(), language=language)

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.stdin.close()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()

    def _read_line(self) -> str:
        line = self._proc.stdout.readline()
        if not line:
            raise WorkerError("C worker closed its output")
        return line.decode("utf-8", errors="replace").rstrip("\n")
