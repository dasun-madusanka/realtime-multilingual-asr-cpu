const el = (id) => document.getElementById(id);

const ui = {
  file: el("file"),
  language: el("language"),
  play: el("play"),
  start: el("start"),
  stop: el("stop"),
  status: el("status"),
  stable: el("stable"),
  unstable: el("unstable"),
  sent: el("m-sent"),
  first: el("m-first"),
  partials: el("m-partials"),
  final: el("m-final"),
  total: el("m-total"),
  decodes: el("m-decodes"),
  lang: el("m-lang"),
};

const METRICS = ["sent", "first", "partials", "final", "total", "decodes", "lang"];

let wav = null;
let audioUrl = null;
let player = null;
let ws = null;
let timer = null;
let startedAt = 0;
let firstTextShown = false;
let partialCount = 0;
let gotFinal = false;

function setStatus(text, isError = false) {
  ui.status.textContent = text;
  ui.status.classList.toggle("error", isError);
}

function reset() {
  ui.stable.textContent = "";
  ui.unstable.textContent = "";
  for (const key of METRICS) ui[key].textContent = "-";
  firstTextShown = false;
  partialCount = 0;
  gotFinal = false;
}

ui.file.addEventListener("change", async () => {
  wav = null;
  ui.start.disabled = true;
  const file = ui.file.files[0];
  if (!file) return;

  try {
    wav = parseWav(await file.arrayBuffer());
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    audioUrl = URL.createObjectURL(file);
    setStatus(`Loaded ${file.name} (${wav.durationSec.toFixed(1)} s)`);
    ui.start.disabled = false;
  } catch (err) {
    setStatus(err.message, true);
  }
});

ui.start.addEventListener("click", () => {
  reset();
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
  ws.onerror = () => setStatus("Could not connect to the backend. Is it running?", true);
  ws.onclose = () => {
    stopSending();
    // Keep an earlier server error visible instead of overwriting it.
    if (!gotFinal && !ui.status.classList.contains("error")) {
      setStatus("Connection closed before the final transcript arrived.", true);
    }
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
      partialCount++;
      ui.partials.textContent = partialCount;
      showText(msg.stable, msg.unstable);
      break;

    case "final":
      gotFinal = true;
      showText(msg.text, "");
      ui.final.textContent = `${msg.final_ms} ms`;
      ui.total.textContent = `${msg.total_ms} ms`;
      ui.decodes.textContent = `${msg.decodes} / ${msg.decode_ms} ms`;
      ui.lang.textContent = msg.language || "-";
      if (!firstTextShown && msg.first_text_ms != null) {
        ui.first.textContent = `${msg.first_text_ms} ms`;
      }
      setStatus(msg.text ? "Done." : "Done. No speech was recognised.");
      ws.close();
      break;

    case "error":
      setStatus(`Server error: ${msg.message}`, true);
      break;
  }
}

const CJK = /[　-鿿＀-￯]/;

function showText(stable, unstable) {
  // Same rule as the server: no space next to Chinese characters.
  const gap = stable && unstable && !CJK.test(stable.slice(-1) + unstable[0]) ? " " : "";
  ui.stable.textContent = stable;
  ui.unstable.textContent = gap + unstable;
  if (!firstTextShown && (stable || unstable)) {
    firstTextShown = true;
    ui.first.textContent = `${Math.round(performance.now() - startedAt)} ms`;
  }
}

// Send chunks on a fixed clock so the stream runs at real-time speed.
function streamAudio() {
  const chunkBytes = (CONFIG.sampleRate * 2 * CONFIG.chunkMs) / 1000;
  const total = wav.pcm.byteLength;
  let offset = 0;
  let sent = 0;
  startedAt = performance.now();

  if (ui.play.checked && audioUrl) {
    player = new Audio(audioUrl);
    player.play().catch(() => {});  // playback is just for the demo
  }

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
  if (player) {
    player.pause();
    player = null;
  }
}

function sendStop() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "stop" }));
    setStatus("Waiting for final transcript...");
  }
}
