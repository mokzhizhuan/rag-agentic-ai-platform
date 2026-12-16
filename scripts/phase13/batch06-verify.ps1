param([ValidateSet('Activate','Verify','Smoke','Regression','Disable')][string]$Mode='Verify',[string]$HistoricalBundle)
$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '../..'))
$profiles = @('compose','--profile','phase13-cache','--profile','phase13-tasks','--profile','phase13-legacy')
function Run-Docker([string[]]$Arguments) {
    & docker @profiles @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Docker operation failed: $($Arguments[0])" }
}
function Get-Running {
    $lines = @(& docker @profiles ps --status running --services)
    if ($LASTEXITCODE -ne 0) { throw 'Container status failed.' }
    return $lines
}
function Assert-Idle {
    $code = "from chat.models import AgentRun,AgentApproval; from artifacts.jobs import GenerationJob; from knowledge.models import KnowledgeDocument; import json; print('IDLE='+json.dumps([AgentRun.objects.filter(status__in=['queued','running','awaiting_approval']).count(),AgentApproval.objects.filter(status__in=['pending','approved']).count(),GenerationJob.objects.filter(status__in=['queued','running']).count(),KnowledgeDocument.objects.filter(status='processing').count()]))"
    $lines = @(& docker @profiles exec -T backend python manage.py shell --no-imports -c $code)
    if ($LASTEXITCODE -ne 0) { throw 'Idle preflight failed.' }
    $markers = @($lines | Where-Object { $_ -like 'IDLE=*' })
    if ($markers.Count -ne 1) { throw 'Missing idle marker.' }
    $v = ConvertFrom-Json -InputObject ($markers[0].Substring(5))
    if ($v.Count -ne 4 -or @($v | Where-Object { $_ -ne 0 }).Count -ne 0) { throw 'Active jobs, approvals or ingestion remain.' }
}
function Assert-TestDb {
    $code = "from django.db import connection; import json; c=connection.cursor(); test=connection.creation._get_test_db_name(); c.execute('SELECT 1 FROM pg_database WHERE datname=%s',[test]); print('DB='+json.dumps([connection.settings_dict['NAME'],test,bool(c.fetchone())])); c.close()"
    $lines = @(& docker @profiles exec -T backend python manage.py shell --no-imports -c $code)
    if ($LASTEXITCODE -ne 0) { throw 'Database preflight failed.' }
    $markers = @($lines | Where-Object { $_ -like 'DB=*' })
    if ($markers.Count -ne 1) { throw 'Missing database marker.' }
    $v = ConvertFrom-Json -InputObject ($markers[0].Substring(3))
    if ($v.Count -ne 3 -or $v[0] -ne 'ragdb' -or $v[1] -ne 'test_ragdb' -or $v[2] -isnot [bool] -or $v[2]) { throw 'Expected ragdb and absent test_ragdb. Do not delete databases automatically.' }
}
function Preserve-CacheMode {
    $code = "import os,json; print(json.dumps([os.getenv('RAG_AGENT_CACHE_BACKEND','sqlite'),os.getenv('RAG_PHASE13_DJANGO_CACHE','0')]))"
    $lines = @(& docker @profiles exec -T backend python -c $code)
    if ($LASTEXITCODE -ne 0) { throw 'Cache configuration preflight failed.' }
    $v = ConvertFrom-Json -InputObject ($lines -join "`n")
    if ($v.Count -ne 2 -or $v[0] -notin @('sqlite','redis') -or $v[1] -notin @('0','1')) { throw 'Unexpected cache configuration.' }
    $env:RAG_AGENT_CACHE_BACKEND = $v[0]
    $env:RAG_PHASE13_DJANGO_CACHE = $v[1]
    if (($v[0] -eq 'redis' -or $v[1] -eq '1') -and 'redis-cache' -notin @(Get-Running)) { throw 'Existing Redis cache is not running.' }
}
function Get-WorkerMode {
    $running = @(Get-Running)
    if ('celery-worker' -in $running -and 'redis-broker' -in $running -and 'generation-worker' -notin $running -and 'agent-worker' -notin $running) { return 'celery' }
    if ('celery-worker' -notin $running -and 'generation-worker' -in $running -and 'agent-worker' -in $running) { return 'polling' }
    throw 'Expected one complete supervised execution mode.'
}
function Wait-Backend {
    for ($attempt=0; $attempt -lt 30; $attempt++) {
        $previous = $ErrorActionPreference
        try {
            $ErrorActionPreference = 'Continue'
            & docker @profiles exec -T backend python -c "import requests; r=requests.get('http://127.0.0.1:8000/api/health/',timeout=2); raise SystemExit(0 if r.status_code==200 else 1)" 2>$null
            $healthExit = $LASTEXITCODE
        } finally { $ErrorActionPreference = $previous }
        if ($healthExit -eq 0) { return }
        Start-Sleep -Seconds 2
    }
    throw 'Backend health endpoint not ready. Inspect backend logs.'
}
function Preserve-QuotaMode {
    $v = @(& docker @profiles exec -T backend python -c "import os; print(os.getenv('RAG_PHASE13_QUOTAS','0'))")
    if ($LASTEXITCODE -ne 0 -or $v.Count -ne 1 -or $v[0] -notin @('0','1')) { throw 'Quota mode preflight failed.' }
    $env:RAG_PHASE13_QUOTAS = $v[0]
}
function Preserve-PoolMode {
    $v = @(& docker @profiles exec -T backend python -c "import os; print(os.getenv('RAG_DB_POOL','0'))")
    if ($LASTEXITCODE -ne 0 -or $v.Count -ne 1 -or $v[0] -notin @('0','1')) { throw 'Pool mode preflight failed.' }
    $env:RAG_DB_POOL = $v[0]
    $v = @(& docker @profiles exec -T backend python -c "import os; print(os.getenv('RAG_DB_POOL_MAX','4'))")
    if ($LASTEXITCODE -ne 0 -or $v.Count -ne 1 -or $v[0] -notmatch '^[1-8]$') { throw 'Pool size preflight failed.' }
    $env:RAG_DB_POOL_MAX = $v[0]
}
if ($Mode -eq 'Regression') {
    Assert-Idle
    if ($HistoricalBundle) { & "$PSScriptRoot/../phase12/regression.ps1" -HistoricalBundle $HistoricalBundle }
    else { & "$PSScriptRoot/../phase12/regression.ps1" }
    return
}
Assert-Idle
$workerMode = Get-WorkerMode
$workers = if ($workerMode -eq 'celery') { @('celery-worker') } else { @('generation-worker','agent-worker') }
if ($Mode -in @('Activate','Disable')) {
    Preserve-CacheMode
    Preserve-QuotaMode
    Preserve-PoolMode
    $env:RAG_TASK_EXECUTION_MODE = $workerMode
    $env:RAG_AI_RESOURCES = if ($Mode -eq 'Activate') { '1' } else { '0' }
    Run-Docker @('config','--quiet')
    Run-Docker @('exec','-T','backend','python','-c','from core.ai_resources import settings; settings(); print(''AI configuration valid'')')
    Assert-Idle
    Run-Docker (@('stop') + $workers)
    Run-Docker @('up','-d','--no-deps','--force-recreate','backend')
    Wait-Backend
    Run-Docker (@('up','-d','--no-deps','--force-recreate') + $workers)
    foreach ($service in (@('backend') + $workers)) {
        Run-Docker @('exec','-T',$service,'python','-c',"from core.ai_resources import enabled,settings; assert enabled()==bool($($env:RAG_AI_RESOURCES)); settings(); print('AI resource mode verified')")
    }
    if ((Get-WorkerMode) -ne $workerMode) { throw 'Worker mode changed unexpectedly.' }
    Run-Docker @('ps')
    return
}
foreach ($service in (@('backend') + $workers)) {
    Run-Docker @('exec','-T',$service,'python','-c',"from core.ai_resources import enabled; assert enabled()")
}
if ($Mode -eq 'Verify') {
    Run-Docker @('exec','-T','backend','python','-m','unittest','core.ai_resources_test')
}
$dir = Join-Path $env:LOCALAPPDATA ('RagPlatform/phase13/batch06-' + (Get-Date -Format yyyyMMdd-HHmmssfff))
New-Item -ItemType Directory -Path $dir | Out-Null
$result = @(& docker @profiles exec -T -e AI_PROVIDER=ollama -e EMBEDDING_PROVIDER=ollama backend python -m core.ai_resources_smoke)
$code = $LASTEXITCODE
$result | Set-Content -Encoding UTF8 (Join-Path $dir 'live.json')
$result
if ($code -ne 0) { throw 'AI resource smoke failed; inspect output before repeating.' }
$data = ConvertFrom-Json -InputObject ($result -join "`n")
if ($data.status -ne 'pass') { throw 'AI smoke did not pass.' }
& docker stats --no-stream --format '{{.Name}} | {{.CPUPerc}} | {{.MemUsage}}' | Set-Content -Encoding UTF8 (Join-Path $dir 'resources.txt')
if ($LASTEXITCODE -ne 0) { throw 'Docker resource snapshot failed.' }
Get-CimInstance Win32_OperatingSystem | Select-Object TotalVisibleMemorySize,FreePhysicalMemory | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $dir 'host-memory.json')
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    & nvidia-smi --query-gpu=memory.total,memory.used,utilization.gpu --format=csv,noheader,nounits | Set-Content -Encoding UTF8 (Join-Path $dir 'gpu.txt')
    if ($LASTEXITCODE -ne 0) { Write-Warning 'GPU snapshot unavailable.' }
}
Write-Host "Batch 6 verification passed. Reports: $dir"
