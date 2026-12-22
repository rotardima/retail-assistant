$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
New-Item -ItemType Directory -Force -Path 'runtime' | Out-Null
function Get-CheckedFile([string]$Uri,[string]$Path,[string]$Hash) {
    if (-not (Test-Path -LiteralPath $Path) -or (Get-FileHash -LiteralPath $Path).Hash -ne $Hash) {
        curl.exe -fL --retry 2 --connect-timeout 20 --max-time 700 --silent --show-error -o $Path $Uri
        if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $Path).Hash -ne $Hash) { throw "Download or checksum failed: $Path" }
    }
}
Get-CheckedFile 'https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-win-cpu-x64.zip' 'runtime/llama.zip' '5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef'
Expand-Archive -LiteralPath 'runtime/llama.zip' -DestinationPath 'runtime/cpu' -Force
Get-CheckedFile 'https://huggingface.co/ggml-org/Qwen3-Reranker-0.6B-Q8_0-GGUF/resolve/main/qwen3-reranker-0.6b-q8_0.gguf' 'runtime/reranker.gguf' '22c9979ce4fbcdc5acdc310c6641c32797eff1aa980b8f7a2db8a8ea23429a48'
Write-Output 'Reranker ready'
