# Builds the C runtime (antirez/qwen-asr) and our worker on Windows.
# Needs MSYS2 MinGW gcc on PATH (C:\msys64\mingw64\bin). Downloads the source
# at a fixed commit and the official OpenBLAS build into this folder.
#
#   .\runtimes\qwen-asr-c\build.ps1
#
# Output: runtimes\qwen-asr-c\bin\qwen_asr.exe, asr_worker.exe, libopenblas.dll
$ErrorActionPreference = "Stop"

$here = $PSScriptRoot
$src = Join-Path $here "src"
$blas = Join-Path $here "openblas"
$bin = Join-Path $here "bin"
$commit = "9246942"
$blasVersion = "0.3.34"

if (-not (Get-Command gcc -ErrorAction SilentlyContinue)) {
    $env:PATH = "C:\msys64\mingw64\bin;" + $env:PATH
}
if (-not (Get-Command gcc -ErrorAction SilentlyContinue)) {
    throw "gcc not found. Install MSYS2 and the mingw-w64-x86_64-gcc package."
}

# git writes progress to stderr, which Windows PowerShell treats as an error
cmd /c "git clone -q https://github.com/antirez/qwen-asr `"$src`" 2>nul"
cmd /c "git -C `"$src`" checkout -q $commit"
if ($LASTEXITCODE -ne 0) { throw "could not get qwen-asr at $commit" }

if (-not (Test-Path (Join-Path $blas "lib\libopenblas.dll.a"))) {
    $zip = Join-Path $env:TEMP "openblas-$blasVersion.zip"
    $url = "https://github.com/OpenMathLib/OpenBLAS/releases/download/v$blasVersion/OpenBLAS-$blasVersion-x64.zip"
    Invoke-WebRequest $url -OutFile $zip
    Expand-Archive $zip $blas -Force
}

New-Item -ItemType Directory -Force $bin | Out-Null
$compat = Join-Path $here "win_compat"
$lib = "qwen_asr.c qwen_asr_kernels.c qwen_asr_kernels_generic.c qwen_asr_kernels_neon.c " +
       "qwen_asr_kernels_avx.c qwen_asr_audio.c qwen_asr_encoder.c qwen_asr_decoder.c " +
       "qwen_asr_tokenizer.c qwen_asr_safetensors.c"
$flags = "-O3 -march=native -ffast-math -D_FILE_OFFSET_BITS=64 -DUSE_BLAS -DUSE_OPENBLAS " +
         "-I`"$compat`" -include `"$compat\win_compat.h`" -I`"$blas\include`" -I`"$src`""
$link = "-L`"$blas\lib`" -lopenblas -lm -lpthread"

Push-Location $src
try {
    foreach ($target in @(
        @{ out = "qwen_asr.exe"; main = "main.c" },
        @{ out = "asr_worker.exe"; main = "`"$here\asr_worker.c`"" }
    )) {
        Write-Host "building $($target.out)"
        cmd /c "gcc $flags -o `"$bin\$($target.out)`" $($target.main) $lib $link"
        if ($LASTEXITCODE -ne 0) { throw "build failed: $($target.out)" }
    }
} finally {
    Pop-Location
}
Copy-Item (Join-Path $blas "bin\libopenblas.dll") $bin -Force
Write-Host "done: $bin"
