# Architecture

## Current design

```mermaid
flowchart LR
    UI["Web UI<br/>(HTML + JS)"] -- "WebSocket<br/>PCM chunks (100 ms)" --> API["FastAPI backend<br/>/ws/transcribe"]
    API --> S["CallSession<br/>(one per call)"]
    S --> SEG["Segmenter<br/>cuts at pauses / 8 s"]
    SEG --> W["Decode worker<br/>(1 decode per call at a time)"]
    W --> ASR["Qwen3-ASR 0.6B<br/>int8, CPU<br/>(shared, one decode at a time)"]
    ASR --> W
    W -- "partial: stable + unstable" --> API
    API -- "partial / final text<br/>+ latency" --> UI
```

- **Web UI**: reads the WAV in the browser, checks the format, sends 100 ms chunks at real-time speed and
  shows stable text (black) and the current guess (grey).
- **WebSocket API**: one connection per call leg. JSON for control and results, binary frames for audio.
  See [protocol.md](protocol.md).
- **CallSession**: buffers the call, cuts it into segments and runs a background worker so receiving
  audio never waits for the model.
- **ASR engine**: one Qwen3-ASR model loaded at startup and shared by every call. A lock lets one decode
  run at a time, because the model isn't safe to call from several threads at once.

## Scaling idea

_To be written after the load test._
