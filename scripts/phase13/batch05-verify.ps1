param([ValidateSet('Baseline','Activate','Verify','Smoke','Regression','Disable')][string]$Mode='Verify',[string]$HistoricalBundle)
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
function Save-Report([string]$Dir,[string]$Flag,[string]$Name) {
    $result = @(& docker @profiles exec -T -e "RAG_DB_POOL=$Flag" backend python -m core.database_smoke)
    $code = $LASTEXITCODE
    $result | Set-Content -Encoding UTF8 (Join-Path $Dir $Name)
    $result
    if ($code -ne 0) { throw "Database smoke failed: $Name; report: $Dir" }
    $data = ConvertFrom-Json -InputObject ($result -join "`n")
    if ($data.status -ne 'pass') { throw 'Database smoke did not pass.' }
}
if ($Mode -eq 'Regression') {
    Assert-Idle
    if ($HistoricalBundle) { & "$PSScriptRoot/../phase12/regression.ps1" -HistoricalBundle $HistoricalBundle }
    else { & "$PSScriptRoot/../phase12/regression.ps1" }
    return
}
Assert-Idle
$workerMode = Get-WorkerMode
if ($Mode -in @('Activate','Disable')) {
    Preserve-CacheMode
    Preserve-QuotaMode
    $env:RAG_TASK_EXECUTION_MODE = $workerMode
    $env:RAG_DB_POOL = if ($Mode -eq 'Activate') { '1' } else { '0' }
    Run-Docker @('config','--quiet')
    if ($Mode -eq 'Activate') {
        Run-Docker @('exec','-T','-e','RAG_DB_POOL=0','backend','python','manage.py','migrate','--noinput')
        Run-Docker @('exec','-T','-e','RAG_DB_POOL=0','backend','python','manage.py','makemigrations','--check','--dry-run')
    }
    Assert-Idle
    Run-Docker @('up','-d','--no-deps','--force-recreate','backend')
    Wait-Backend
    Run-Docker @('exec','-T','backend','python','manage.py','check')
    Run-Docker @('exec','-T','backend','python','manage.py','shell','--no-imports','-c',"from django.db import connection; assert bool(connection.settings_dict.get('OPTIONS',{}).get('pool')) == bool($($env:RAG_DB_POOL)); print('Pool mode verified')")
    if ((Get-WorkerMode) -ne $workerMode) { throw 'Worker mode changed unexpectedly.' }
    Run-Docker @('ps')
    return
}
$dir = Join-Path $env:LOCALAPPDATA ('RagPlatform/phase13/batch05-' + (Get-Date -Format yyyyMMdd-HHmmssfff))
New-Item -ItemType Directory -Path $dir | Out-Null
if ($Mode -eq 'Baseline') {
    Save-Report $dir '0' 'baseline.json'
    Write-Host "Baseline saved: $dir"
    return
}
Run-Docker @('exec','-T','backend','python','manage.py','shell','--no-imports','-c',"from django.db import connection; assert connection.settings_dict.get('OPTIONS',{}).get('pool'); print('Pool enabled')")
if ($Mode -eq 'Verify') {
    Assert-TestDb
    Run-Docker @('exec','-T','-e','RAG_DB_POOL=0','-e','RAG_PHASE13_QUOTAS=0','backend','python','manage.py','test','core.database_test','--verbosity','1')
    Assert-TestDb
}
Save-Report $dir '0' 'direct.json'
Save-Report $dir '1' 'pooled.json'
& docker stats --no-stream --format '{{.Name}} | {{.CPUPerc}} | {{.MemUsage}}' | Set-Content -Encoding UTF8 (Join-Path $dir 'resources.txt')
if ($LASTEXITCODE -ne 0) { throw 'Resource snapshot failed.' }
if ((Get-WorkerMode) -ne $workerMode) { throw 'Worker mode changed unexpectedly.' }
Write-Host "Batch 5 verification passed. Reports: $dir"
