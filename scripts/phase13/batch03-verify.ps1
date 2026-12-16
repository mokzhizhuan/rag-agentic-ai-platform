param([ValidateSet('Activate','Verify','Smoke','Regression','RestorePolling')][string]$Mode='Verify',[string]$HistoricalBundle)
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
    if ($v.Count -ne 4 -or @($v | Where-Object { $_ -ne 0 }).Count -ne 0) { throw 'Active jobs, approvals, or ingestion remain. Do not switch modes.' }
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
function Assert-CeleryMode {
    $running = @(Get-Running)
    if ('celery-worker' -notin $running -or 'redis-broker' -notin $running -or 'generation-worker' -in $running -or 'agent-worker' -in $running) { throw 'Expected Celery and broker running, both legacy workers stopped.' }
    Run-Docker @('exec','-T','celery-worker','python','-c',"import os; assert os.getenv('RAG_TASK_EXECUTION_MODE')=='celery'; print('Celery mode configured')")
}
if ($Mode -eq 'Activate') {
    Assert-Idle
    if ('celery-worker' -in @(Get-Running)) { throw 'Celery already running. Use Verify.' }
    Preserve-CacheMode
    $env:RAG_TASK_EXECUTION_MODE = 'celery'
    Run-Docker @('config','--quiet')
    Run-Docker @('build','backend','agent-worker','generation-worker','celery-worker')
    Run-Docker @('up','-d','--wait','redis-broker')
    Assert-Idle
    Run-Docker @('stop','generation-worker','agent-worker')
    Run-Docker @('up','-d','--no-deps','backend')
    Run-Docker @('exec','-T','backend','python','-m','pip','check')
    Run-Docker @('exec','-T','backend','python','manage.py','check')
    Run-Docker @('up','-d','--no-deps','celery-worker')
    Assert-CeleryMode
    Run-Docker @('ps')
    Write-Host 'Celery activation passed. Run Verify next.'
    return
}
if ($Mode -eq 'RestorePolling') {
    Assert-Idle
    Preserve-CacheMode
    $env:RAG_TASK_EXECUTION_MODE = 'polling'
    Run-Docker @('stop','celery-worker')
    Run-Docker @('up','-d','--no-deps','generation-worker','agent-worker')
    Run-Docker @('stop','redis-broker')
    Run-Docker @('ps')
    Write-Host 'Polling mode restored. Broker volume retained.'
    return
}
if ($Mode -eq 'Regression') {
    Assert-Idle
    if ($HistoricalBundle) { & "$PSScriptRoot/../phase12/regression.ps1" -HistoricalBundle $HistoricalBundle }
    else { & "$PSScriptRoot/../phase12/regression.ps1" }
    return
}
Assert-CeleryMode
Assert-Idle
Run-Docker @('exec','-T','redis-broker','redis-cli','ping')
if ($Mode -eq 'Verify') {
    Assert-TestDb
    Run-Docker @('exec','-T','-e','RAG_AGENT_CACHE_BACKEND=sqlite','-e','RAG_PHASE13_DJANGO_CACHE=0','-e','RAG_LANGSMITH_ENABLED=false','-e','RAG_LANGFUSE_ENABLED=false','-e','RAG_AGENT_TOOL_TRANSPORT=native','backend','python','manage.py','test','core.background_tasks_test','artifacts.worker_regression_test','artifacts.worker_cancellation_test','artifacts.worker_concurrency_test','chat.durable_test','--verbosity','1')
    Assert-TestDb
}
Assert-Idle
$dir = Join-Path $env:LOCALAPPDATA ('RagPlatform/phase13/batch03-' + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $dir | Out-Null
# Save stdout only; do not merge native stderr into a terminating PowerShell error.
$report = @(& docker @profiles exec -T -e AI_PROVIDER=ollama -e EMBEDDING_PROVIDER=ollama -e RAG_LANGSMITH_ENABLED=false -e RAG_LANGFUSE_ENABLED=false backend python -m core.background_smoke)
$exitCode = $LASTEXITCODE
$report | Set-Content -Encoding UTF8 (Join-Path $dir 'live.json')
$report
& docker stats --no-stream --format '{{.Name}} | {{.CPUPerc}} | {{.MemUsage}}' | Set-Content -Encoding UTF8 (Join-Path $dir 'resources.txt')
if ($LASTEXITCODE -ne 0) { throw 'Resource snapshot failed.' }
Get-Content (Join-Path $dir 'resources.txt')
if ($exitCode -ne 0) { throw "Live benchmark failed. Inspect $dir; do not retry uncertain jobs automatically." }
$v = ConvertFrom-Json -InputObject ($report -join "`n")
if ($v.status -ne 'pass') { throw 'Live benchmark acceptance failed.' }
Assert-CeleryMode
Write-Host "Batch 3 live verification passed. Reports: $dir"
