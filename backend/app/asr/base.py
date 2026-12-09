from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class Transcript:
    text: str
    language: str | None = None


class ASREngine(ABC):
    """Common interface so the runtime (Python / C++) can be swapped."""

    name: str = "base"

    @abstractmethod
    def transcribe(self, pcm: bytes, language: str = "auto") -> Transcript:
        """pcm: 16 kHz mono 16-bit little-endian samples."""

    def close(self) -> None:
        """Free the model or worker process. Nothing to do by default."""
