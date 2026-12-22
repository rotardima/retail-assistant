$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$gen=$null
$ranker=$null
try {
    if (-not (Get-NetTCPConnection -LocalPort 8125 -State Listen -ErrorAction SilentlyContinue)) {
        $gen=& '.\scripts\qwen4.ps1' -Background
    }
    if (-not (Get-NetTCPConnection -LocalPort 8126 -State Listen -ErrorAction SilentlyContinue)) {
        $ranker=Start-Process -FilePath '.\runtime\cpu\llama-server.exe' -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardError "$projectRoot\data\quality-cpu.log" -ArgumentList @('--host','127.0.0.1','--port','8126','-m','runtime/reranker.gguf','--reranking','--pooling','rank','--threads','8','--parallel','1','-c','8192','-b','2048','-ub','2048','--no-ui','--cors-origins','localhost')
    }
    foreach ($port in @(8125,8126)) {
        $ready=$false
        for ($i=0; $i -lt 135; $i++) {
            if (($gen -and $gen.HasExited) -or ($ranker -and $ranker.HasExited)) {throw 'Model process stopped. Check data/qwen4.log and data/quality-cpu.log.'}
            try {
                $response=Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 2
                if ($response.status -eq 'ok') { $ready=$true;break }
            } catch {}
            Start-Sleep -Seconds 1
        }
        if (-not $ready) { throw "Local port $port not ready" }
    }
    & '.\.venv\Scripts\python.exe' -X utf8 -u -m evaluation.run_quality | Tee-Object -FilePath 'data/quality-local.log' -Append
    if ($LASTEXITCODE -ne 0) {throw 'Benchmark interrupted'}
} finally {
    if ($ranker -and -not $ranker.HasExited) { $ranker.Kill() }
    if ($gen -and -not $gen.HasExited) { $gen.Kill() }
}
