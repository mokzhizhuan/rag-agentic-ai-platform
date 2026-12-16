param([ValidateSet('Verify','Regression')][string]$Mode='Verify',[string]$HistoricalBundle)
$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '../..'))
function Invoke-Docker([string[]]$Arguments) {
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Docker command failed: $($Arguments[0]) $($Arguments[1])" }
}
if ($Mode -eq 'Regression') {
    # Invoke directly; do not redirect native stderr under Stop in Windows PowerShell 5.1.
    if ($HistoricalBundle) { & "$PSScriptRoot/../phase12/regression.ps1" -HistoricalBundle $HistoricalBundle }
    else { & "$PSScriptRoot/../phase12/regression.ps1" }
    return
}
Invoke-Docker @('compose','config','--quiet')
Invoke-Docker @('compose','exec','-T','redis-cache','redis-cli','ping')
Invoke-Docker @('compose','exec','-T','-e','RAG_AGENT_CACHE_BACKEND=sqlite','backend','python','-m','unittest','ai_frameworks.langgraph_agent.performance_test','ai_frameworks.langgraph_agent.redis_cache_test')
$run = [guid]::NewGuid().ToString('N')
$dir = Join-Path $env:LOCALAPPDATA ("RagPlatform/phase13/batch02-" + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $dir | Out-Null
$module = 'ai_frameworks.langgraph_agent.redis_cache_smoke'
$seed = & docker compose exec -T -e RAG_PHASE13_DJANGO_CACHE=1 backend python -m $module seed $run
if ($LASTEXITCODE -ne 0) { throw 'Seed benchmark failed.' }
$seed | Set-Content -Encoding UTF8 (Join-Path $dir 'seed.json')
$peer = & docker compose exec -T -e RAG_PHASE13_DJANGO_CACHE=1 agent-worker python -m $module peer $run
if ($LASTEXITCODE -ne 0) { throw 'Peer benchmark failed.' }
$peer | Set-Content -Encoding UTF8 (Join-Path $dir 'peer.json')
$a = ($seed -join "`n") | ConvertFrom-Json
$b = ($peer -join "`n") | ConvertFrom-Json
if ($a.status -ne 'pass' -or $b.status -ne 'pass' -or $a.vector_sha256 -ne $b.vector_sha256) { throw 'Cross-container acceptance failed.' }
& docker stats --no-stream --format '{{.Name}} | {{.CPUPerc}} | {{.MemUsage}}' | Set-Content -Encoding UTF8 (Join-Path $dir 'resources.txt')
if ($LASTEXITCODE -ne 0) { throw 'Resource snapshot failed.' }
$seed; $peer
Write-Host "Batch 2 targeted verification passed. Reports: $dir"
