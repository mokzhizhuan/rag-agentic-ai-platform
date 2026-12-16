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
function Assert-QuotaMode([string]$Expected) {
    Run-Docker @('exec','-T','backend','python','-c',"import os; assert os.getenv('RAG_PHASE13_QUOTAS','0')=='$Expected'; print('Quota mode verified')")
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
if ($Mode -in @('Activate','Disable')) {
    Assert-Idle
    $workerMode = Get-WorkerMode
    $env:RAG_TASK_EXECUTION_MODE = $workerMode
    Preserve-CacheMode
    $env:RAG_PHASE13_QUOTAS = if ($Mode -eq 'Activate') { '1' } else { '0' }
    Run-Docker @('config','--quiet')
    if ($Mode -eq 'Activate') {
        Run-Docker @('exec','-T','-e','RAG_PHASE13_QUOTAS=1','backend','python','manage.py','quota_maintenance')
        Run-Docker @('exec','-T','backend','python','manage.py','migrate','core','0001','--noinput')
        Run-Docker @('exec','-T','backend','python','manage.py','makemigrations','--check','--dry-run')
    }
    Assert-Idle
    Run-Docker @('up','-d','--no-deps','--force-recreate','backend')
    Wait-Backend
    Assert-QuotaMode $env:RAG_PHASE13_QUOTAS
    Run-Docker @('exec','-T','backend','python','manage.py','check')
    if ($Mode -eq 'Activate') {
        # Source is bind-mounted; restart only the selected workers to load the new internal handoff.
        if ($workerMode -eq 'celery') { Run-Docker @('restart','celery-worker') }
        else { Run-Docker @('restart','generation-worker','agent-worker') }
    }
    if ((Get-WorkerMode) -ne $workerMode) { throw 'Worker mode changed unexpectedly.' }
    Run-Docker @('ps')
    Write-Host "Quota mode $($env:RAG_PHASE13_QUOTAS) active. Worker mode preserved: $workerMode"
    return
}
if ($Mode -eq 'Regression') {
    Assert-Idle
    if ($HistoricalBundle) { & "$PSScriptRoot/../phase12/regression.ps1" -HistoricalBundle $HistoricalBundle }
    else { & "$PSScriptRoot/../phase12/regression.ps1" }
    return
}
Assert-QuotaMode '1'
Assert-Idle
$workerMode = Get-WorkerMode
if ($Mode -eq 'Verify') {
    Assert-TestDb
    Run-Docker @('exec','-T','-e','RAG_PHASE13_QUOTAS=0','-e','AI_PROVIDER=ollama','-e','EMBEDDING_PROVIDER=ollama','-e','RAG_LANGSMITH_ENABLED=false','-e','RAG_LANGFUSE_ENABLED=false','-e','RAG_AGENT_CACHE_BACKEND=sqlite','-e','RAG_PHASE13_DJANGO_CACHE=0','backend','python','manage.py','test','core.quotas_test','--verbosity','1')
    Assert-TestDb
    Run-Docker @('exec','-T','frontend','npx','--no-install','tsc','-p','tsconfig.integration-test.json')
    Run-Docker @('exec','-T','frontend','node','-e',"require('node:fs').writeFileSync('.integration-test-build/package.json', JSON.stringify({type:'commonjs'}))")
    Run-Docker @('exec','-T','frontend','node','--test','tests/systemIntegration.test.cjs')
}
Assert-Idle
$dir = Join-Path $env:LOCALAPPDATA ('RagPlatform/phase13/batch04-' + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $dir | Out-Null
$report = @(& docker @profiles exec -T backend python -m core.quota_smoke)
$exitCode = $LASTEXITCODE
$report | Set-Content -Encoding UTF8 (Join-Path $dir 'live.json')
$report
if ($exitCode -ne 0) { throw "Quota smoke failed. Report: $dir" }
& docker stats --no-stream --format '{{.Name}} | {{.CPUPerc}} | {{.MemUsage}}' | Set-Content -Encoding UTF8 (Join-Path $dir 'resources.txt')
if ($LASTEXITCODE -ne 0) { throw 'Resource snapshot failed.' }
if ((Get-WorkerMode) -ne $workerMode) { throw 'Worker mode changed unexpectedly.' }
Write-Host "Batch 4 targeted verification passed. Reports: $dir"
