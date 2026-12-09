from app.asr.base import ASREngine
from app.config import Settings


def create_engine(settings: Settings) -> ASREngine:
    if settings.asr_engine == "dummy":
        from app.asr.dummy_engine import DummyEngine
        return DummyEngine()

    if settings.asr_engine == "qwen":
        from app.asr.qwen_engine import QwenASREngine
        return QwenASREngine(settings)

    if settings.asr_engine == "qwen_cpp":
        from app.asr.cpp_engine import QwenCppEngine
        return QwenCppEngine(settings)

    if settings.asr_engine == "whisper":
        from app.asr.whisper_engine import WhisperEngine
        return WhisperEngine(settings)

    raise ValueError(f"Unknown ASR_ENGINE: {settings.asr_engine}")
