# Streaming protocol

One WebSocket connection = one call leg.

Endpoint: `ws://<host>:8000/ws/transcribe`

## Client → server

| Message | Format | Notes |
|---------|--------|-------|
| start | JSON `{"type": "start", "language": "en", "sample_rate": 16000}` | `language`: `auto`, `en`, `zh`, `id` |
| audio | binary | Raw 16-bit little-endian PCM, 16 kHz mono. 100 ms = 3200 bytes |
| stop | JSON `{"type": "stop"}` | End of audio, server returns the final transcript |

## Server → client

| Message | Example |
|---------|---------|
| started | `{"type": "started", "call_id": "a1b2c3d4"}` |
| partial | `{"type": "partial", "text": "hello every"}` |
| final | `{"type": "final", "text": "hello everyone", "audio_seconds": 4.2, "processing_ms": 850, "total_ms": 5100}` |
| error | `{"type": "error", "message": "Audio must be 16 kHz mono PCM"}` |

## Flow

```
client                         server
  |-- start ------------------->|
  |<----------------- started --|
  |-- audio (every 100 ms) ---->|
  |<----------------- partial --|   (while audio is streaming)
  |-- stop -------------------->|
  |<------------------- final --|
```
