import io
import wave

import pytest

from app.audio import InvalidAudioError, read_wav


def make_wav(rate=16000, channels=1, width=2, seconds=1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        wav.writeframes(b"\x00" * int(rate * seconds) * channels * width)
    return buf.getvalue()


def test_valid_wav():
    info = read_wav(make_wav(seconds=2))
    assert info.duration == pytest.approx(2.0)
    assert len(info.pcm) == 16000 * 2 * 2


def test_wrong_sample_rate():
    with pytest.raises(InvalidAudioError):
        read_wav(make_wav(rate=44100))


def test_stereo_rejected():
    with pytest.raises(InvalidAudioError):
        read_wav(make_wav(channels=2))


def test_not_a_wav():
    with pytest.raises(InvalidAudioError):
        read_wav(b"this is not audio")
