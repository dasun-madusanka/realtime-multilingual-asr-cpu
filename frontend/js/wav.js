// Reads the RIFF header and returns the raw PCM bytes.
function parseWav(buffer) {
  const view = new DataView(buffer);
  const tag = (offset) =>
    String.fromCharCode(...new Uint8Array(buffer, offset, 4));

  if (buffer.byteLength < 44 || tag(0) !== "RIFF" || tag(8) !== "WAVE") {
    throw new Error("Not a WAV file");
  }

  let offset = 12;
  let fmt = null;
  let pcm = null;

  while (offset + 8 <= buffer.byteLength) {
    const id = tag(offset);
    const size = view.getUint32(offset + 4, true);
    const body = offset + 8;

    if (id === "fmt ") {
      fmt = {
        format: view.getUint16(body, true),
        channels: view.getUint16(body + 2, true),
        sampleRate: view.getUint32(body + 4, true),
        bitsPerSample: view.getUint16(body + 14, true),
      };
    } else if (id === "data") {
      pcm = buffer.slice(body, body + size);
      break;
    }
    offset = body + size + (size % 2);
  }

  if (!fmt || !pcm) throw new Error("WAV file is missing fmt or data chunk");
  if (fmt.format !== 1) throw new Error("Only Linear PCM WAV is supported");
  if (fmt.sampleRate !== CONFIG.sampleRate) throw new Error(`Expected 16000 Hz, got ${fmt.sampleRate} Hz`);
  if (fmt.channels !== 1) throw new Error("Audio must be mono");
  if (fmt.bitsPerSample !== 16) throw new Error("Audio must be 16-bit");

  return { pcm, durationSec: pcm.byteLength / (CONFIG.sampleRate * 2) };
}
