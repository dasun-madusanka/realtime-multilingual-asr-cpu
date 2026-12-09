const CONFIG = {
  wsUrl: "ws://127.0.0.1:8000/ws/transcribe",
  sampleRate: 16000,
  // 100 ms per chunk = 3200 bytes of 16-bit mono audio.
  chunkMs: 100,
};
