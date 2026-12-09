import numpy as np

RATE = 16000


def tone(ms: int, amplitude: float = 0.3) -> bytes:
    """A 440 Hz sine, loud enough to count as speech."""
    t = np.arange(RATE * ms // 1000) / RATE
    return (np.sin(2 * np.pi * 440 * t) * amplitude * 32767).astype("<i2").tobytes()


def silence(ms: int) -> bytes:
    return b"\x00\x00" * (RATE * ms // 1000)


def chunks(pcm: bytes, ms: int = 100):
    size = RATE * 2 * ms // 1000
    for i in range(0, len(pcm), size):
        yield pcm[i:i + size]


def seconds(pcm: bytes) -> float:
    return len(pcm) / (RATE * 2)
