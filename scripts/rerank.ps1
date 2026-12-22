$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
& '.\runtime\cpu\llama-server.exe' --host 127.0.0.1 --port 8126 -m 'runtime/reranker.gguf' --reranking --pooling rank --threads 8 --parallel 1 -c 8192 -b 2048 -ub 2048 --no-ui --cors-origins localhost 2>&1 | Out-File -LiteralPath 'data/reranker.log' -Encoding utf8
