import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _list(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "8000"))
    allowed_origins: list[str] = field(
        default_factory=lambda: _list(os.getenv("ALLOWED_ORIGINS", "http://localhost:5500"))
    )

    asr_engine: str = os.getenv("ASR_ENGINE", "dummy")
    model_id: str = os.getenv("MODEL_ID", "Qwen/Qwen3-ASR-0.6B")
    model_dir: str = os.getenv("MODEL_DIR", "../models/Qwen3-ASR-0.6B")
    cpu_threads: int = int(os.getenv("CPU_THREADS", "4"))

    sample_rate: int = 16000
    sample_width: int = 2  # 16-bit PCM
    channels: int = 1


settings = Settings()
