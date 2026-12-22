param(
    [ValidateSet("ollama","llama","off")][string]$Engine="ollama",
    [int]$Port=8177,
    [switch]$NoRerank,
    [switch]$OpenBrowser,
    [switch]$Demo
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) { throw 'Run install.ps1 first.' }
$target = @('backend.app:app')
if ($Demo) {
    $Engine = 'off'
    $target = @('backend.demo:create_app', '--factory')
} elseif (-not $env:RETAIL_POSTGRES -and -not $env:RETAIL_DATA -and -not (Test-Path -LiteralPath 'data/retail.db')) {
    throw 'Import an archive with install.ps1 or start run.ps1 -Demo.'
}
$env:RETAIL_ENGINE=$Engine
$env:RETAIL_RERANK='no'
$env:RETAIL_WARMUP='0'
$runner=$null
$generator=$null
$browserJob=$null
$url="http://127.0.0.1:$Port/"
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    if ($OpenBrowser -and -not $Demo) {
        try {
            $page=Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3 -MaximumRedirection 0
            if ($page.Content -match '/static/app\.js' -and $page.Content -match '/static/mark\.svg') {
                Write-Host "Already running at $url"
                Start-Process -FilePath $url
                return
            }
        } catch {}
    }
    throw "Port $Port is already in use. Check http://127.0.0.1:$Port/ or specify -Port."
}
if ($Engine -eq 'llama') {
    $env:RETAIL_GEN='Qwen4-35B-A3B'
    $env:RETAIL_EMBED_CPU='1'
} else {
    $env:RETAIL_GEN='qwen3:4b'
    $env:RETAIL_EMBED_CPU='0'
    if ($Engine -eq 'ollama') { $env:RETAIL_WARMUP='1' }
}
try {
    if ($Engine -eq 'llama') {
        if (-not (Get-NetTCPConnection -LocalPort 8125 -State Listen -ErrorAction SilentlyContinue)) {
            $generator=& '.\scripts\qwen4.ps1' -Background
        }
        $ready=$false
        for ($i=0; $i -lt 120; $i++) {
            if ($generator -and $generator.HasExited) { throw 'Qwen4 stopped. Check data/qwen4.log.' }
            try {
                $health=Invoke-RestMethod -Uri 'http://127.0.0.1:8125/health' -TimeoutSec 2
                if ($health.status -eq 'ok') { $ready=$true; break }
            } catch {}
            Start-Sleep -Milliseconds 750
        }
        if (-not $ready) { throw 'Qwen4 not ready. Check data/qwen4.log.' }
        $env:RETAIL_WARMUP='1'
    }
    if (-not $NoRerank -and $Engine -ne 'off' -and (Test-Path -LiteralPath 'runtime/reranker.gguf')) {
        $env:RETAIL_RERANK='yes'
        $listener=Get-NetTCPConnection -LocalPort 8126 -State Listen -ErrorAction SilentlyContinue
        if (-not $listener) {
            $runner=Start-Process -FilePath '.\runtime\cpu\llama-server.exe' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardError "$PSScriptRoot\data\rank.log" -ArgumentList @('--host','127.0.0.1','--port','8126','-m','runtime/reranker.gguf','--reranking','--pooling','rank','--threads','8','--parallel','1','-c','8192','-b','2048','-ub','2048','--no-ui','--cors-origins','localhost')
        }
    }
    Write-Host "Retail Assistant: $url  |  $Engine  |  Ctrl+C to stop"
    if ($OpenBrowser) {
        $browserJob=Start-Job -ArgumentList $url -ScriptBlock {
            param($address)
            for ($i=0; $i -lt 240; $i++) {
                try {
                    $response=Invoke-WebRequest -UseBasicParsing -Uri $address -TimeoutSec 2 -MaximumRedirection 0
                    if ($response.StatusCode -eq 200 -and $response.Content -match '/static/app.js') {
                        Start-Process -FilePath $address
                        break
                    }
                } catch {}
                Start-Sleep -Seconds 1
            }
        }
    }
    & '.\.venv\Scripts\python.exe' -X utf8 -m uvicorn @target --host 127.0.0.1 --port $Port --no-access-log
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1073741510) { throw "Server stopped with exit code $LASTEXITCODE" }
} finally {
    if ($browserJob) { Remove-Job -Job $browserJob -Force -ErrorAction SilentlyContinue }
    if ($runner -and -not $runner.HasExited) { $runner.Kill() }
    if ($generator -and -not $generator.HasExited) { $generator.Kill() }
}
