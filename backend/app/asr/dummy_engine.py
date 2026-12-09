from app.asr.base import ASREngine, Transcript


class DummyEngine(ASREngine):
    """Returns fake text. Useful for testing the UI and streaming without the model."""

    name = "dummy"

    def transcribe(self, pcm: bytes, language: str = "auto") -> Transcript:
        seconds = len(pcm) / 32000
        return Transcript(text=f"[dummy] received {seconds:.1f}s of audio", language=language)
