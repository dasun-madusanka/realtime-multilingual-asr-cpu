import asyncio

from app.asr.base import ASREngine, Transcript
from app.session import CallSession, join_text
from tests.audio_helpers import chunks, silence, tone


class FakeEngine(ASREngine):
    """Returns the audio length as text and records every call."""

    def __init__(self, fail: bool = False) -> None:
        self.calls: list[float] = []
        self.fail = fail

    def transcribe(self, pcm: bytes, language: str = "auto") -> Transcript:
        if self.fail:
            raise RuntimeError("model crashed")
        secs = round(len(pcm) / 32000, 1)
        self.calls.append(secs)
        return Transcript(text=f"<{secs}s>", language="English")


async def stream(session: CallSession, pcm: bytes) -> dict:
    # Waiting after each chunk acts like a CPU that keeps up with real time.
    for c in chunks(pcm):
        session.add_chunk(c)
        await session.drain()
    return await session.finish()


def run_call(pcm: bytes, engine: ASREngine | None = None):
    sent: list[dict] = []

    async def send(msg: dict) -> None:
        sent.append(msg)

    async def main():
        session = CallSession("en", engine or FakeEngine(), send)
        return await stream(session, pcm)

    final = asyncio.run(main())
    return final, sent


def test_final_joins_segments_in_order():
    final, _ = run_call(tone(1500) + silence(700) + tone(1000))
    assert final["type"] == "final"
    # second segment keeps 0.1 s of the pause as lead-in
    assert final["text"] == "<2.1s> <1.1s>"
    assert final["language"] == "English"


def test_partials_are_sent_while_streaming():
    _, sent = run_call(tone(3000))
    partials = [m for m in sent if m["type"] == "partial"]
    assert partials
    assert all(m["stable"] == "" for m in partials)
    assert partials[-1]["unstable"]


def test_stable_text_appears_after_a_pause():
    _, sent = run_call(tone(1500) + silence(700) + tone(2000))
    stables = [m["stable"] for m in sent if m["type"] == "partial"]
    assert "<2.1s>" in stables


def test_stop_right_after_a_partial_reuses_it():
    engine = FakeEngine()
    # Partials at 1 s and 2 s. Stop adds no new audio, so the last segment
    # is exactly what the 2 s partial already decoded.
    final, _ = run_call(tone(2000), engine)
    assert engine.calls == [1.0, 2.0]
    assert final["text"] == "<2.0s>"


def test_slow_engine_does_not_queue_up_decodes():
    class SlowEngine(FakeEngine):
        def transcribe(self, pcm, language="auto"):
            import time
            time.sleep(0.05)
            return super().transcribe(pcm, language)

    engine = SlowEngine()

    async def main():
        async def send(_):
            pass
        session = CallSession("en", engine, send)
        for c in chunks(tone(5000)):
            session.add_chunk(c)  # no waiting: audio arrives faster than decoding
        return await session.finish()

    asyncio.run(main())
    # 5 s of audio with a 1 s interval would be 5 partials if they queued;
    # with one decode at a time most are skipped.
    assert len(engine.calls) <= 3


def test_silence_only_call_has_no_text_and_no_decodes():
    engine = FakeEngine()
    final, _ = run_call(silence(3000), engine)
    assert final["text"] == ""
    assert engine.calls == []


def test_engine_failure_reports_error():
    final, sent = run_call(tone(2000), FakeEngine(fail=True))
    assert any(m["type"] == "error" for m in sent)
    assert final["type"] == "final"


def test_join_text_spacing():
    assert join_text(["hello", "world"]) == "hello world"
    assert join_text(["你好", "世界"]) == "你好世界"
    assert join_text(["", "  hi ", ""]) == "hi"
