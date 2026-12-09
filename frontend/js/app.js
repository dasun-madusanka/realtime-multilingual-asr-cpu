const el = (id) => document.getElementById(id);

const ui = {
  file: el("file"),
  language: el("language"),
  start: el("start"),
  stop: el("stop"),
  status: el("status"),
  transcript: el("transcript"),
  sent: el("m-sent"),
  first: el("m-first"),
  final: el("m-final"),
  total: el("m-total"),
};

let wav = null;
let ws = null;
let timer = null;
let startedAt = 0;
let firstTextShown = false;

function setStatus(text, isError = false) {
  ui.status.textContent = text;
  ui.status.classList.toggle("error", isError);
}

function resetMetrics() {
  ui.transcript.textContent = "";
  for (const key of ["sent", "first", "final", "total"]) ui[key].textContent = "-";
  firstTextShown = false;
}

ui.file.addEventListener("change", async () => {
  wav = null;
  ui.start.disabled = true;
  const file = ui.file.files[0];
  if (!file) return;

  try {
    wav = parseWav(await file.arrayBuffer());
    setStatus(`Loaded ${file.name} (${wav.durationSec.toFixed(1)} s)`);
    ui.start.disabled = false;
  } catch (err) {
    setStatus(err.message, true);
  }
});

ui.start.addEventListener("click", () => {
  resetMetrics();
  ws = new WebSocket(CONFIG.wsUrl);
  ws.binaryType = "arraybuffer";

  ws.onopen = () => {
    ws.send(JSON.stringify({
      type: "start",
      language: ui.language.value,
      sample_rate: CONFIG.sampleRate,
    }));
  };

  ws.onmessage = (event) => handleMessage(JSON.parse(event.data));
  ws.onerror = () => setStatus("Could not connect to the backend.", true);
  ws.onclose = () => {
    stopSending();
    ui.start.disabled = !wav;
    ui.stop.disabled = true;
  };

  ui.start.disabled = true;
  ui.stop.disabled = false;
  setStatus("Connecting...");
});

ui.stop.addEventListener("click", () => {
  stopSending();
  sendStop();
});

function handleMessage(msg) {
  switch (msg.type) {
    case "started":
      setStatus(`Streaming (call ${msg.call_id})...`);
      streamAudio();
      break;

    case "partial":
      showFirstTextLatency();
      ui.transcript.textContent = msg.text;
      break;

    case "final":
      showFirstTextLatency();
      ui.transcript.textContent = msg.text;
      ui.final.textContent = `${msg.processing_ms} ms`;
      ui.total.textContent = `${msg.total_ms} ms`;
      setStatus("Done.");
      ws.close();
      break;

    case "error":
      setStatus(`Server error: ${msg.message}`, true);
      break;
  }
}

function showFirstTextLatency() {
  if (firstTextShown) return;
  firstTextShown = true;
  ui.first.textContent = `${Math.round(performance.now() - startedAt)} ms`;
}

// Send chunks on a fixed clock so the stream runs at real-time speed.
function streamAudio() {
  const chunkBytes = (CONFIG.sampleRate * 2 * CONFIG.chunkMs) / 1000;
  const total = wav.pcm.byteLength;
  let offset = 0;
  let sent = 0;
  startedAt = performance.now();

  const tick = () => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;

    const due = Math.floor((performance.now() - startedAt) / CONFIG.chunkMs) + 1;
    while (sent < due && offset < total) {
      ws.send(wav.pcm.slice(offset, offset + chunkBytes));
      offset += chunkBytes;
      sent++;
    }
    ui.sent.textContent = `${(Math.min(offset, total) / (CONFIG.sampleRate * 2)).toFixed(1)} s`;

    if (offset >= total) {
      sendStop();
      return;
    }
    timer = setTimeout(tick, CONFIG.chunkMs / 2);
  };
  tick();
}

function stopSending() {
  clearTimeout(timer);
  timer = null;
}

function sendStop() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "stop" }));
    setStatus("Waiting for final transcript...");
  }
}
