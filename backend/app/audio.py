import io
import wave
from dataclasses import dataclass

from app.config import settings


class InvalidAudioError(ValueError):
    pass


@dataclass
class WavInfo:
    sample_rate: int
    channels: int
    sample_width: int
    duration: float
    pcm: bytes


def read_wav(data: bytes) -> WavInfo:
    """Parse a WAV file and check it is 16 kHz, mono, 16-bit PCM."""
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            info = WavInfo(
                sample_rate=wav.getframerate(),
                channels=wav.getnchannels(),
                sample_width=wav.getsampwidth(),
                duration=wav.getnframes() / wav.getframerate(),
                pcm=wav.readframes(wav.getnframes()),
            )
    except (wave.Error, EOFError) as e:
        raise InvalidAudioError(f"Not a valid PCM WAV file: {e}") from e

    if info.sample_rate != settings.sample_rate:
        raise InvalidAudioError(f"Expected 16000 Hz, got {info.sample_rate} Hz")
    if info.channels != settings.channels:
        raise InvalidAudioError(f"Expected mono, got {info.channels} channels")
    if info.sample_width != settings.sample_width:
        raise InvalidAudioError(f"Expected 16-bit samples, got {info.sample_width * 8}-bit")

    return info
