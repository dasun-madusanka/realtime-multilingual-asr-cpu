# Converts any audio file to 16 kHz mono 16-bit PCM WAV. Needs ffmpeg on PATH.
# Usage: .\scripts\convert_audio.ps1 input.mp3 samples\en\en_01.wav
param(
    [Parameter(Mandatory = $true)][string]$InputFile,
    [Parameter(Mandatory = $true)][string]$OutputFile
)

ffmpeg -y -i $InputFile -ar 16000 -ac 1 -c:a pcm_s16le $OutputFile
