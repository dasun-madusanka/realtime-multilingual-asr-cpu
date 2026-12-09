from app.asr.base import ASREngine


class DummyEngine(ASREngine):
    """Returns fake text. Useful for testing the UI and streaming without the model."""

    def transcribe(self, pcm: bytes, language: str = "auto") -> str:
        seconds = len(pcm) / 32000
        return f"[dummy] received {seconds:.1f}s of audio ({language})"
