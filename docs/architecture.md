# Architecture

## Current design

```mermaid
flowchart LR
    UI["Web UI<br/>(HTML + JS)"] -- "WebSocket<br/>PCM chunks (100 ms)" --> API["FastAPI backend<br/>/ws/transcribe"]
    API --> S["CallSession<br/>(buffer + timing)"]
    S --> ASR["Qwen3-ASR<br/>(CPU)"]
    ASR --> S
    API -- "partial / final text<br/>+ latency" --> UI
```

## Scaling idea

_To be written after the load test._
