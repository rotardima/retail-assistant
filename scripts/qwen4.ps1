param([int]$CpuMoe=18,[int]$Context=8192,[int]$Port=8125,[switch]$Background)
$ErrorActionPreference = 'Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$part1='runtime/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf'
$part2='runtime/Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf'
if ((Get-Item -LiteralPath $part1).Length -ne 20516282464 -or (Get-Item -LiteralPath $part2).Length -ne 11520258240) {
    throw 'Qwen4 download incomplete. Run scripts/download_qwen4.py.'
}
$bin=Join-Path $projectRoot 'runtime/cuda/llama-server.exe'
if (-not (Test-Path -LiteralPath $bin)) { throw 'CUDA runtime missing. Run scripts/download_qwen4.py.' }
# Release only the models used by this project, never user programs.
if ((Get-Command ollama -ErrorAction SilentlyContinue) -and (Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue)) {
    $loaded=ollama ps | Out-String
    foreach ($name in @('qwen3:4b','qwen3-embedding:0.6b')) {
        if ($loaded.Contains($name)) { ollama stop $name | Out-Null }
    }
}
$argList=@('--host','127.0.0.1','--port',"$Port",'-m',$part1,'--alias','Qwen4-35B-A3B',
    '--load-mode','mmap','--lazy-mode','on','-ot','per_layer_token_embd=CPU',
    '--n-cpu-moe',"$CpuMoe",'-ngl','all','--no-repack','-c',"$Context",
    '-b','512','-ub','256','-t','8','--parallel','1','--flash-attn','on',
    '--reasoning','off','--no-ui','--cors-origins','localhost','--no-warmup','--sleep-idle-seconds','900')
Write-Host "Qwen4-35B-A3B, $CpuMoe CPU MoE layers, $Context tokens. Log: data/qwen4.log"
if ($Background) {
    return Start-Process -FilePath $bin -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardError "$projectRoot\data\qwen4.log" -ArgumentList $argList
}
& $bin @argList 2>&1 | Out-File -LiteralPath 'data/qwen4.log' -Encoding utf8
exit $LASTEXITCODE
