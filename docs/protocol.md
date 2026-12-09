# Streaming protocol

One WebSocket connection = one call leg.

Endpoint: `ws://<host>:8000/ws/transcribe`

## Client → server

| Message | Format | Notes |
|---------|--------|-------|
| start | JSON `{"type": "start", "language": "en", "sample_rate": 16000}` | `language`: `auto`, `en`, `zh`, `id` |
| audio | binary | Raw 16-bit little-endian PCM, 16 kHz mono. 100 ms = 3200 bytes. Max 1 s per message |
| stop | JSON `{"type": "stop"}` | End of audio. Server decodes what's left and returns the final transcript |

## Server → client

| Message | Example |
|---------|---------|
| started | `{"type": "started", "call_id": "a1b2c3d4"}` |
| partial | `{"type": "partial", "stable": "hello everyone", "unstable": "this is a te", "audio_seconds": 4.2}` |
| final | see below |
| error | `{"type": "error", "message": "Audio must be 16 kHz mono PCM"}` |

`stable` is text from finished segments. It only grows and never changes.
`unstable` is the current guess for the segment still being spoken. It can change in the next partial.
The UI shows `stable + unstable`.

Final message:

```json
{
  "type": "final",
  "text": "hello everyone this is a test",
  "language": "English",
  "audio_seconds": 6.1,
  "first_text_ms": 2350,
  "final_ms": 1800,
  "total_ms": 7900,
  "decodes": 7,
  "decode_ms": 6400
}
```

| Field | Meaning |
|-------|---------|
| `first_text_ms` | From the first audio chunk to the first recognised text (server side) |
| `final_ms` | From `stop` to the final result: how long the caller waits after speaking |
| `total_ms` | From the first audio chunk to the final result |
| `decodes` / `decode_ms` | Number of model calls and CPU time spent in them |

## How partial results are made

```
audio ──> segmenter ──> [ seg 1 ][ seg 2 ][ seg 3 ... (in progress)
           (cuts at a pause      │        │          │
            or after 8 s)        ▼        ▼          ▼
                            decoded once, fixed   re-decoded every ~1 s
                                 = stable             = unstable
```

- Audio is cut into segments at pauses (>= 600 ms of quiet), or after 8 s if nobody pauses.
- Each finished segment is decoded once and its text becomes stable.
- The segment still in progress is re-decoded when at least 1 s of new audio has arrived.
- Each call has at most one decode running. If the CPU is slower than real time, partials simply arrive less often instead of piling up.

## Flow

```
client                         server
  |-- start ------------------->|
  |<----------------- started --|
  |-- audio (every 100 ms) ---->|
  |<----------------- partial --|   (whenever a decode finishes)
  |-- audio ------------------->|
  |<----------------- partial --|
  |-- stop -------------------->|
  |<------------------- final --|
```
