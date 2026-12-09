# Sample audio

One folder per language. Each WAV has a matching `.txt` with the reference transcript, used for accuracy (WER / CER).

```
samples/
├── en/  en_01.wav  en_01.txt
├── zh/  zh_01.wav  zh_01.txt
└── id/  id_01.wav  id_01.txt
```

Format: 16 kHz, mono, 16-bit Linear PCM WAV. Use `scripts/convert_audio.ps1` to convert other files.

## Sources

| File | Language | Duration | Source / License |
|------|----------|----------|------------------|
| en/en_01.wav | English | 15.1 s | Qwen3-ASR demo audio (`asr_en.wav`), resampled from 48 kHz |
| zh/zh_01.wav | Mandarin | 4.2 s | Qwen3-ASR demo audio (`asr_zh.wav`) |
| id/id_01.wav | Indonesian | 11.6 s | [FLEURS](https://huggingface.co/datasets/google/fleurs) `id_id` dev, CC-BY-4.0 |
| id/id_02.wav | Indonesian | 14.8 s | FLEURS `id_id` dev, CC-BY-4.0 |

Qwen demo clips come from the [Qwen3-ASR repo](https://github.com/QwenLM/Qwen3-ASR).
