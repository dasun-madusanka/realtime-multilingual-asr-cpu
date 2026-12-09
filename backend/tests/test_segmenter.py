from app.segmenter import Segmenter, SegmenterConfig
from tests.audio_helpers import chunks, seconds, silence, tone


def feed(seg: Segmenter, pcm: bytes, ms: int = 100) -> list[bytes]:
    out = []
    for c in chunks(pcm, ms):
        out.extend(seg.add(c))
    return out


def test_cuts_at_pause():
    seg = Segmenter()
    done = feed(seg, tone(1500) + silence(700) + tone(500))

    assert len(done) == 1
    # 1.5 s speech + 0.6 s of the pause that triggered the cut
    assert 2.0 <= seconds(done[0]) <= 2.2
    assert seg.has_speech  # the second word is in progress


def test_short_pause_does_not_cut():
    seg = Segmenter()
    assert feed(seg, tone(1500) + silence(300) + tone(1500)) == []


def test_forces_cut_on_long_speech():
    seg = Segmenter(SegmenterConfig(max_segment_ms=3000))
    done = feed(seg, tone(7000))
    assert 2 <= len(done) <= 4
    # never over the limit, and never a tiny leftover piece
    assert all(1.5 <= seconds(d) <= 3.0 for d in done)


def test_forced_cut_lands_in_the_quiet_gap():
    seg = Segmenter(SegmenterConfig(max_segment_ms=3000))
    # a short 200 ms gap (too short for a normal pause cut) at 2.0-2.2 s
    done = feed(seg, tone(2000) + silence(200) + tone(2000))
    assert len(done) == 1
    assert 2.0 <= seconds(done[0]) <= 2.2


def test_leading_silence_is_trimmed():
    seg = Segmenter()
    feed(seg, silence(5000))
    assert not seg.has_speech
    assert seg.duration_ms <= 1000


def test_odd_chunk_sizes():
    seg = Segmenter()
    pcm = tone(1500) + silence(700)
    done = feed(seg, pcm, ms=37)
    assert len(done) == 1


def test_flush_returns_remaining_audio():
    seg = Segmenter()
    feed(seg, tone(800))
    rest = seg.flush()
    assert 0.79 <= seconds(rest) <= 0.81
    assert seg.duration_ms == 0
