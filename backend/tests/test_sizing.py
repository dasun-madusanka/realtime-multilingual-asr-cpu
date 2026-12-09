import importlib.util
from argparse import Namespace
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "sizing", Path(__file__).resolve().parents[2] / "loadtest" / "sizing.py"
)
sizing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sizing)

BASE = dict(cpu_per_audio=2.0, rss_mb=1024, speech_ratio=1.0, headroom=0.0,
            threads_per_worker=4, server_vcpu=32, server_ram_gb=64, reserved_ram_gb=4,
            shared_ram_gb=0)


def test_cores_scale_with_calls():
    e = sizing.estimate(50, Namespace(**BASE))
    assert e["vcpu"] == 100          # 50 calls x 2 cores
    assert e["workers"] == 25        # 100 cores / 4 threads
    assert e["servers"] == 4         # 100 / 32 rounded up


def test_silence_and_headroom_change_the_estimate():
    quiet = sizing.estimate(100, Namespace(**{**BASE, "speech_ratio": 0.5}))
    busy = sizing.estimate(100, Namespace(**{**BASE, "headroom": 0.5}))
    assert quiet["vcpu"] == 100
    assert busy["vcpu"] == 300


def test_ram_can_be_the_limit():
    e = sizing.estimate(50, Namespace(**{**BASE, "rss_mb": 8192, "threads_per_worker": 1}))
    assert e["limit"] == "RAM"


def test_shared_weights_count_once_per_server():
    e = sizing.estimate(50, Namespace(**{**BASE, "shared_ram_gb": 2}))
    assert e["ram_gb"] == 25 + 4 * (4 + 2)   # 25 workers x 1 GB + 4 servers x (OS + shared)
