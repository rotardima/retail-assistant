param(
    [string]$Archive = "$env:USERPROFILE\Downloads\Dataset.zip",
    [string]$Python,
    [switch]$SkipModels,
    [switch]$Demo
)
$ErrorActionPreference = 'Stop'
if (-not $Demo) {
    if (-not (Test-Path -LiteralPath $Archive -PathType Leaf)) { throw 'Dataset.zip not found. Use -Archive or -Demo.' }
    $Archive = (Resolve-Path -LiteralPath $Archive).Path
}
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    if ($Python) {
        & $Python -m venv .venv
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        py -3.12 -m venv .venv
    } else {
        python -m venv .venv
    }
    if ($LASTEXITCODE) {throw 'Cannot create venv. Use -Python with a Python 3.12 executable.'}
}
$py=Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
& $py -m pip install -r backend/requirements.txt
if ($LASTEXITCODE) {throw 'Dependency installation failed'}
if ($Demo) {
    Write-Output 'Ready. Run ./run.ps1 -Demo'
    return
}
& $py -X utf8 -m backend.ingest $Archive
if ($LASTEXITCODE) {throw 'Import failed'}
if (-not $SkipModels) {
    ollama pull qwen3-embedding:0.6b
    if ($LASTEXITCODE) {throw 'Embedding download failed'}
    & $py -X utf8 -m backend.models
    if ($LASTEXITCODE) {throw 'Indexing failed'}
    ollama pull qwen3:4b
    if ($LASTEXITCODE) {throw 'Generation model download failed'}
}
if ($SkipModels) { Write-Output 'Ready. Run ./run.ps1 -Engine off' }
else { Write-Output 'Ready. Run ./run.ps1' }
