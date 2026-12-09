from fastapi.testclient import TestClient

from app.main import app


def test_health():
    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ok"


def test_metrics_counts_active_calls():
    with TestClient(app) as client:
        before = client.get("/metrics").json()
        assert before["active_calls"] == 0
        assert before["rss_mb"] > 0
        assert before["cpu_seconds"] >= 0

        with client.websocket_connect("/ws/transcribe"):
            assert client.get("/metrics").json()["active_calls"] == 1

        assert client.get("/metrics").json()["active_calls"] == 0


def test_stream_start_audio_stop():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/transcribe") as ws:
            ws.send_json({"type": "start", "language": "en", "sample_rate": 16000})
            assert ws.receive_json()["type"] == "started"

            ws.send_bytes(b"\x00" * 3200)  # 100 ms
            ws.send_json({"type": "stop"})
            final = ws.receive_json()
            assert final["type"] == "final"
            assert final["audio_seconds"] == 0.1


def test_audio_before_start_is_rejected():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/transcribe") as ws:
            ws.send_bytes(b"\x00" * 640)
            assert ws.receive_json()["type"] == "error"
