import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")


def env(name: str, default: str):
    # Read at Settings() time, not import time, so scripts can override env vars.
    return field(default_factory=lambda: os.getenv(name, default))


def env_int(name: str, default: int):
    return field(default_factory=lambda: int(os.getenv(name, str(default))))


def env_path(name: str, default: str):
    # Relative paths are taken from the project root, so it works from any folder.
    return field(default_factory=lambda: str(PROJECT_ROOT / os.getenv(name, default)))


def env_list(name: str, default: str):
    return field(default_factory=lambda: [
        item.strip() for item in os.getenv(name, default).split(",") if item.strip()
    ])


@dataclass(frozen=True)
class Settings:
    host: str = env("HOST", "127.0.0.1")
    port: int = env_int("PORT", 8000)
    allowed_origins: list[str] = env_list("ALLOWED_ORIGINS", "http://localhost:5500")

    asr_engine: str = env("ASR_ENGINE", "dummy")  # dummy | qwen | qwen_cpp | whisper
    model_id: str = env("MODEL_ID", "Qwen/Qwen3-ASR-0.6B")
    model_dir: str = env_path("MODEL_DIR", "models/Qwen3-ASR-0.6B")
    cpu_threads: int = env_int("CPU_THREADS", 4)
    max_new_tokens: int = env_int("MAX_NEW_TOKENS", 256)
    precision: str = env("PRECISION", "int8")  # int8 | float32 | bfloat16
    cpp_worker: str = env_path("CPP_WORKER", "runtimes/qwen-asr-c/bin/asr_worker.exe")
    whisper_model: str = env("WHISPER_MODEL", "small")

    # Streaming
    partial_interval_ms: int = env_int("PARTIAL_INTERVAL_MS", 1000)
    max_segment_ms: int = env_int("MAX_SEGMENT_MS", 8000)
    min_silence_ms: int = env_int("MIN_SILENCE_MS", 600)
    silence_rms: float = field(default_factory=lambda: float(os.getenv("SILENCE_RMS", "0.01")))

    sample_rate: int = 16000
    sample_width: int = 2  # 16-bit PCM
    channels: int = 1


settings = Settings()
