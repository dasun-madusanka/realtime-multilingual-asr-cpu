# Architecture

## Current design

```mermaid
flowchart LR
    UI["Web UI<br/>(HTML + JS)"] -- "WebSocket<br/>PCM chunks (100 ms)" --> API["FastAPI backend<br/>/ws/transcribe"]
    API --> S["CallSession<br/>(one per call)"]
    S --> SEG["Segmenter<br/>cuts at pauses / 8 s"]
    SEG --> W["Decode worker<br/>(1 decode per call at a time)"]
    W --> ASR["Qwen3-ASR 0.6B on CPU<br/>C runtime worker (bf16) or Python (int8)<br/>(shared, one decode at a time)"]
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

## What limits it today (measured)

The load test showed CPU flat at ~49% while final latency grew with every added call. The limit is the
single model behind one lock: calls queue for one decoder. Thread scaling showed that giving that one
decoder more threads barely helps (6 threads = 1.5x speed for 4x the CPU). See [report.md](report.md).

The engine behind the lock can be the Python model (`qwen`), the C runtime in a worker process
(`qwen_cpp`, ~1.8x less CPU) or Whisper (`whisper`). The C runtime moves the bottleneck but doesn't remove
it: one worker still decodes one segment at a time.

## Scaling idea

```mermaid
flowchart LR
    C["Callers / SBC<br/>(many call legs)"] --> LB["Load balancer<br/>(sticky per call)"]
    LB --> G1["Gateway 1<br/>WebSocket + segmenter"]
    LB --> G2["Gateway 2"]
    G1 --> Q[("Segment queue<br/>per language")]
    G2 --> Q
    Q --> W1["ASR worker<br/>model, 2 threads"]
    Q --> W2["ASR worker"]
    Q --> W3["ASR worker ..."]
    W1 --> R[("Results<br/>pub/sub")]
    W2 --> R
    W3 --> R
    R --> G1
    R --> G2
    M["Metrics:<br/>queue wait, RTF, CPU"] -.-> Q
```

1. **Split the gateway from the model.** Gateways only hold WebSockets and cut audio into segments, which is
   cheap and scales to thousands of connections per box. ASR workers only decode.
2. **Many small workers instead of one big one.** One model per process, 1–2 threads each, about one
   worker per 2 vCPU. Measured: this is 2–4x less CPU per call than one wide worker.
3. **A queue between them.** Finished segments go first (they are final text), partial decodes are
   dropped when the queue is long, so under load callers still get correct final text and only lose
   some partials.
4. **Batching.** A worker takes up to N waiting segments and decodes them in one batch. The weights are
   read once for all of them, which is where most of the time goes on CPU.
5. **Sticky load balancing per call** so one call leg stays on one gateway; any worker can decode any
   segment because segments carry everything needed.
6. **Autoscale on queue wait time**, not CPU: CPU can look fine while calls wait (exactly what the load
   test showed). Add workers when the 95th percentile queue wait passes ~500 ms.
7. **Per-language pools** if one language needs a different model or precision (e.g. bf16 for Indonesian,
   where int8 lost accuracy).
