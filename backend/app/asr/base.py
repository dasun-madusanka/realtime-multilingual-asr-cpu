from abc import ABC, abstractmethod


class ASREngine(ABC):
    """Common interface so the runtime (Python / C++) can be swapped."""

    @abstractmethod
    def transcribe(self, pcm: bytes, language: str = "auto") -> str:
        """pcm: 16 kHz mono 16-bit little-endian samples."""
