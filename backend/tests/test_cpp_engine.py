import io
from dataclasses import replace

import pytest

from app.asr import cpp_engine
from app.asr.cpp_engine import QwenCppEngine, WorkerError
from app.config import Settings


class FakeWorker:
    """Stands in for asr_worker.exe: records requests, replays canned replies."""

    def __init__(self, replies: list[str]) -> None:
        self.pid = 0
        self.returncode = None
        self.stdin = io.BytesIO()
        self.stdin.close = lambda: None
        self.stdout = io.BytesIO("".join(r + "\n" for r in replies).encode())

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def make_engine(monkeypatch, tmp_path):
    worker_exe = tmp_path / "asr_worker.exe"
    worker_exe.touch()

    def make(replies):
        fake = FakeWorker(replies)
        monkeypatch.setattr(cpp_engine.subprocess, "Popen", lambda *a, **k: fake)
        engine = QwenCppEngine(replace(Settings(), cpp_worker=str(worker_exe)))
        return engine, fake

    return make


def test_sends_header_and_pcm(make_engine):
    engine, fake = make_engine(["READY", "OK hello world"])
    pcm = b"\x01\x00" * 3200

    result = engine.transcribe(pcm, "en")

    assert result.text == "hello world"
    assert fake.stdin.getvalue() == b"English 3200\n" + pcm


def test_unknown_language_goes_as_auto(make_engine):
    engine, fake = make_engine(["READY", "OK x"])
    engine.transcribe(b"\x00\x00" * 3200, "auto")
    assert fake.stdin.getvalue().startswith(b"auto 3200\n")


def test_short_audio_is_not_sent(make_engine):
    engine, fake = make_engine(["READY"])
    assert engine.transcribe(b"\x00\x00" * 100, "en").text == ""
    assert fake.stdin.getvalue() == b""


def test_worker_error_is_raised(make_engine):
    engine, _ = make_engine(["READY", "ERR unsupported language"])
    with pytest.raises(WorkerError, match="unsupported language"):
        engine.transcribe(b"\x00\x00" * 3200, "en")


def test_worker_that_never_starts(make_engine):
    with pytest.raises(WorkerError):
        make_engine([])


def test_missing_binary_has_a_clear_message(tmp_path):
    settings = replace(Settings(), cpp_worker=str(tmp_path / "nope.exe"))
    with pytest.raises(FileNotFoundError, match="build.ps1"):
        QwenCppEngine(settings)
