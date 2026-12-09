import logging
import threading
import time
from pathlib import Path

from app.asr.base import ASREngine, Transcript
from app.audio import pcm16_to_float32
from app.config import Settings

log = logging.getLogger(__name__)

# qwen-asr expects full language names, not ISO codes.
LANGUAGE_NAMES = {
    "en": "English",
    "zh": "Chinese",
    "id": "Indonesian",
}

MIN_SAMPLES = 1600  # 100 ms, anything shorter is not worth decoding

# Token budget per decode, from the audio length. Fast speech is ~5-6 tokens/s,
# plus a few for the "language X" prefix. Without this a short, cut-off snippet
# can loop on repeated words until the global limit (256) and take ~30 s.
TOKENS_BASE = 12
TOKENS_PER_SECOND = 8


def quantize_linear_int8(model, max_rows: int = 8192) -> int:
    """Swap every nn.Linear for a dynamic int8 version.

    Layers are converted one at a time and big ones (like the 151k x 1024
    output layer) in slices, so we never hold a full float32 copy in RAM.
    The rest of the model stays in its loaded dtype.
    """
    import torch
    from torch import nn
    from torch.ao.quantization import quantize_dynamic

    class Int8Linear(nn.Module):
        def __init__(self, linear: nn.Linear) -> None:
            super().__init__()
            self.parts = nn.ModuleList()
            w, b = linear.weight.detach(), linear.bias
            for start in range(0, w.shape[0], max_rows):
                rows = w[start:start + max_rows]
                part = nn.Linear(w.shape[1], rows.shape[0], bias=b is not None)
                part.weight.data = rows.float()
                if b is not None:
                    part.bias.data = b.detach()[start:start + max_rows].float()
                self.parts.append(quantize_dynamic(nn.Sequential(part), {nn.Linear}, dtype=torch.qint8)[0])

        def forward(self, x):
            # int8 kernels take float32 in and out; the rest of the model may be bf16.
            dtype = x.dtype
            x = x.float()
            if len(self.parts) == 1:
                out = self.parts[0](x)
            else:
                out = torch.cat([p(x) for p in self.parts], dim=-1)
            return out.to(dtype)

    class Float32Conv(nn.Module):
        # bf16 conv has no fast kernel on AVX2 CPUs and took ~60% of the time
        # in profiling. The conv weights are tiny, so fp32 costs almost no RAM.
        def __init__(self, conv: nn.Module) -> None:
            super().__init__()
            self.conv = conv.float()

        def forward(self, x):
            return self.conv(x.float()).to(x.dtype)

    count = 0
    for parent in list(model.modules()):
        for name, child in list(parent.named_children()):
            if isinstance(child, nn.Linear):
                setattr(parent, name, Int8Linear(child))
                count += 1
            elif isinstance(child, (nn.Conv1d, nn.Conv2d)):
                setattr(parent, name, Float32Conv(child))
    return count


class QwenASREngine(ASREngine):
    name = "qwen"

    def __init__(self, settings: Settings) -> None:
        # Imported here so the dummy engine works without torch installed.
        import torch
        from qwen_asr import Qwen3ASRModel

        torch.set_num_threads(settings.cpu_threads)

        self.max_new_tokens = settings.max_new_tokens
        source = settings.model_dir if Path(settings.model_dir).exists() else settings.model_id
        precision = settings.precision
        log.info("loading %s on CPU (%s, %d threads)", source, precision, settings.cpu_threads)

        # int8 starts from bf16 weights so loading never needs the full fp32 copy.
        load_dtype = torch.float32 if precision == "float32" else torch.bfloat16

        t0 = time.perf_counter()
        self.model = Qwen3ASRModel.from_pretrained(
            source,
            dtype=load_dtype,
            device_map="cpu",
            low_cpu_mem_usage=True,
            max_inference_batch_size=1,
            max_new_tokens=settings.max_new_tokens,
        )

        if precision == "int8":
            n = quantize_linear_int8(self.model.model)
            log.info("quantized %d linear layers to int8", n)

        # One model instance is shared by all calls. generate() is not safe to
        # run from several threads at once, so calls take turns.
        self._lock = threading.Lock()

        # The first decode is several times slower (weights paged in, kernels
        # built). Pay that here instead of on the first real call.
        self.transcribe(b"\x00\x00" * 16000)

        self.load_seconds = time.perf_counter() - t0
        log.info("model ready in %.1fs", self.load_seconds)

    def transcribe(self, pcm: bytes, language: str = "auto") -> Transcript:
        audio = pcm16_to_float32(pcm)
        if audio.size < MIN_SAMPLES:
            return Transcript(text="", language=None)

        seconds = audio.size / 16000
        budget = min(self.max_new_tokens, TOKENS_BASE + int(TOKENS_PER_SECOND * seconds))

        with self._lock:
            self.model.max_new_tokens = budget
            result = self.model.transcribe(
                audio=(audio, 16000),
                language=LANGUAGE_NAMES.get(language),  # None = auto detect
            )[0]

        return Transcript(text=result.text.strip(), language=result.language)
