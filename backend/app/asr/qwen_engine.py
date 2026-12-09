from app.asr.base import ASREngine
from app.config import Settings


class QwenASREngine(ASREngine):
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        # TODO: load Qwen3-ASR on CPU (step 2).
        raise NotImplementedError("Qwen3-ASR engine not implemented yet")

    def transcribe(self, pcm: bytes, language: str = "auto") -> str:
        raise NotImplementedError
