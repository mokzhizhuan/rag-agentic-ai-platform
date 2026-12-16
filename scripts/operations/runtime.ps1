param([ValidateSet('Start','Stop','Restart','Status','Validate','LowMemory','Persist','SelfTest','Verify','Regression')][string]$Mode='Status')
$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '../..'))
$desired = Get-Content -Raw (Join-Path $PSScriptRoot 'runtime-settings.json') | ConvertFrom-Json
$keys = @('COMPOSE_PROFILES','RAG_TASK_EXECUTION_MODE','RAG_AGENT_CACHE_BACKEND','RAG_PHASE13_DJANGO_CACHE','RAG_PHASE13_QUOTAS','RAG_DB_POOL','RAG_DB_POOL_MAX','RAG_AI_RESOURCES')
$expected = @('phase13-cache,phase13-tasks','celery','redis','1','1','1','4','1')
if (@($desired.PSObject.Properties).Count -ne $keys.Count) { throw 'Unexpected runtime settings.' }
for ($i=0;$i -lt $keys.Count;$i++) {
    if ($desired.($keys[$i]) -cne $expected[$i]) { throw 'Invalid approved runtime settings.' }
}
foreach ($control in @('COMPOSE_FILE','COMPOSE_ENV_FILES','COMPOSE_DISABLE_ENV_FILE')) {
    if (-not [string]::IsNullOrEmpty([Environment]::GetEnvironmentVariable($control,'Process'))) { throw 'Unsupported Compose file or dotenv override in the shell.' }
}
$all = @('compose','--profile','phase13-cache','--profile','phase13-tasks','--profile','phase13-legacy')
$normal = @('compose','--profile','phase13-cache','--profile','phase13-tasks')
function Invoke-NativeDocker([string[]]$Arguments) {
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw 'Docker operation failed; inspect local output.' }
}
function Running {
    $v = @(& docker @all ps --status running --services)
    if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect running services.' }
    return $v
}
function Assert-Mode {
    $v = @(Running)
    if ('generation-worker' -in $v -or 'agent-worker' -in $v) { throw 'Legacy workers running. Finish active work and stop them explicitly before using the optimized runtime.' }
}
function Assert-Idle {
    $v = @(Running)
    if ('backend' -notin $v) {
        if ('celery-worker' -in $v -or 'langflow' -in $v) { throw 'Backend unavailable while execution services run; establish idle state manually.' }
        return
    }
    $code = "from chat.models import AgentRun,AgentApproval; from artifacts.jobs import GenerationJob; from knowledge.models import KnowledgeDocument; import json; print('IDLE='+json.dumps([AgentRun.objects.filter(status__in=['queued','running','awaiting_approval']).count(),AgentApproval.objects.filter(status__in=['pending','approved']).count(),GenerationJob.objects.filter(status__in=['queued','running']).count(),KnowledgeDocument.objects.filter(status='processing').count()]))"
    $lines = @(& docker @all exec -T backend python manage.py shell --no-imports -c $code)
    if ($LASTEXITCODE -ne 0) { throw 'Idle preflight failed.' }
    $markers = @($lines | Where-Object { $_ -like 'IDLE=*' })
    if ($markers.Count -ne 1) { throw 'Idle marker missing.' }
    $counts = ConvertFrom-Json -InputObject ($markers[0].Substring(5))
    if ($counts.Count -ne 4 -or @($counts | Where-Object { $_ -ne 0 }).Count -ne 0) { throw 'Active or queued work remains.' }
}
function Parse-EnvText([string]$Text) {
    # Conservative subset of Compose dotenv syntax. Refuse multiline or unusual
    # assignments rather than guessing whether a managed-looking line is a secret.
    $map = @{}
    foreach ($line in [regex]::Split($Text,'\r?\n')) {
        if ($line -match '^\s*(#.*)?$') { continue }
        if ($line -notmatch '^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') { throw 'Unsupported dotenv syntax; inspect locally.' }
        $name = $Matches[1]
        $value = $Matches[2]
        if ($name -in @('COMPOSE_FILE','COMPOSE_ENV_FILES','COMPOSE_DISABLE_ENV_FILE')) { throw 'Unsupported Compose file or dotenv override in .env.' }
        if ($value.StartsWith("'") -and $value -notmatch '^''(?:[^''\\]|\\.)*''(?:\s+#.*)?\s*$') { throw 'Multiline or unsupported quoted dotenv value.' }
        if ($value.StartsWith('"') -and $value -notmatch '^"(?:[^"\\]|\\.)*"(?:\s+#.*)?\s*$') { throw 'Multiline or unsupported quoted dotenv value.' }
        if ($name -in $keys) {
            if ($name -cnotin $keys -or $map.ContainsKey($name) -or $line -cnotmatch ('^'+[regex]::Escape($name)+'=[A-Za-z0-9_,.-]*$')) { throw 'Duplicate or noncanonical managed assignment in .env; edit locally first.' }
            $map[$name] = $line.Substring($name.Length+1)
        }
    }
    return $map
}
function Read-LocalEnv {
    $p = (Resolve-Path -LiteralPath '.env').Path
    $utf8 = [System.Text.UTF8Encoding]::new($false,$true)
    try { $s = [System.IO.File]::ReadAllText($p,$utf8) } catch { throw 'Cannot read local dotenv file safely.' }
    return @{Path=$p;Text=$s;Map=(Parse-EnvText $s)}
}
function Merge-EnvText([string]$Text) {
    $map = Parse-EnvText $Text
    $s = $Text
    $nl = if ($s.Contains("`r`n")) { "`r`n" } else { "`n" }
    foreach ($key in $keys) {
        $line = "$key=$($desired.$key)"
        if ($map.ContainsKey($key)) {
            $s = [regex]::Replace($s,('(?m)^'+[regex]::Escape($key)+'=[A-Za-z0-9_,.-]*(?=\r?$)'),$line)
        } else {
            if ($s.Length -gt 0 -and -not $s.EndsWith("`n")) { $s += $nl }
            $s += $line + $nl
        }
    }
    return $s
}
function Persist-Settings {
    & git check-ignore -q -- .env
    if ($LASTEXITCODE -ne 0) { throw '.env must be ignored and untracked.' }
    $local = Read-LocalEnv
    $s = Merge-EnvText $local.Text
    if ($s -cne $local.Text) {
        # Atomic same-directory replacement; preserve the original ACL on temporary content.
        $tmp = $local.Path + '.phase13-' + [guid]::NewGuid().ToString('N')
        try {
            New-Item -ItemType File -Path $tmp | Out-Null
            Get-Acl -LiteralPath $local.Path | Set-Acl -LiteralPath $tmp
            [System.IO.File]::WriteAllText($tmp,$s,[System.Text.UTF8Encoding]::new($false))
            if ([System.IO.File]::ReadAllText($local.Path) -cne $local.Text) { throw 'Local dotenv changed during persistence.' }
            [System.IO.File]::Replace($tmp,$local.Path,[NullString]::Value)
        } finally { if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force } }
    }
    Assert-Persisted
    Write-Host 'Approved nonsecret runtime settings persisted in ignored .env.'
}
function Test-EnvMerge {
    $fixture = "# synthetic only`r`nPRIVATE_VALUE='synthetic value'`r`nRAG_DB_POOL=0`r`n"
    $merged = Merge-EnvText $fixture
    if (-not $merged.Contains("PRIVATE_VALUE='synthetic value'`r`n") -or -not $merged.Contains("RAG_DB_POOL=1`r`n")) { throw 'Merge preservation failed.' }
    if ((Merge-EnvText $merged) -cne $merged) { throw 'Merge is not idempotent.' }
    $map = Parse-EnvText $merged
    foreach ($key in $keys) { if ($map[$key] -cne $desired.$key) { throw 'Merge value mismatch.' } }
    foreach ($bad in @("RAG_DB_POOL=0`nRAG_DB_POOL=1", "RAG_DB_POOL = 0", "rag_db_pool=0", "PRIVATE_VALUE='first`nRAG_DB_POOL=0`nlast'")) {
        $rejected = $false
        try { $null = Merge-EnvText $bad } catch { $rejected = $true }
        if (-not $rejected) { throw 'Unsafe dotenv syntax accepted.' }
    }
    Write-Host 'Runtime configuration self-tests passed (7 checks).'
}
function Assert-Persisted {
    $local = Read-LocalEnv
    foreach ($key in $keys) {
        if ($local.Map[$key] -cne $desired.$key) { throw "Persisted configuration drift: $key. Run -Mode Persist." }
    }
}
function Apply-Session {
    foreach ($key in $keys) { [Environment]::SetEnvironmentVariable($key,[string]$desired.$key,'Process') }
}
function Wait-Http([string]$Url,[bool]$RequireStatus) {
    $watch = [Diagnostics.Stopwatch]::StartNew()
    while ($watch.Elapsed.TotalSeconds -lt 180) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3 -MaximumRedirection 0
            if ($r.StatusCode -eq 200 -and (-not $RequireStatus -or (ConvertFrom-Json -InputObject $r.Content).status -eq 'ok')) { return }
        } catch { }
        Start-Sleep -Seconds 2
    }
    throw "Local readiness deadline exceeded: $Url"
}
function Assert-Flags([string]$Service,[bool]$Worker) {
    $code = "import os,json; keys=('RAG_TASK_EXECUTION_MODE','RAG_AGENT_CACHE_BACKEND','RAG_PHASE13_DJANGO_CACHE','RAG_PHASE13_QUOTAS','RAG_DB_POOL','RAG_DB_POOL_MAX','RAG_AI_RESOURCES'); print(json.dumps([os.getenv(k) for k in keys]))"
    $raw = @(& docker @all exec -T $Service python -c $code)
    if ($LASTEXITCODE -ne 0) { throw 'Runtime flag inspection failed.' }
    $v = ConvertFrom-Json -InputObject ($raw -join "`n")
    if ($Worker) {
        if ($v[0] -ne 'celery' -or $v[1] -ne 'redis' -or $v[2] -ne '1' -or $v[3] -ne '1' -or $v[4] -ne '0' -or $v[5] -ne '4' -or $v[6] -ne '1') { throw 'Celery runtime drift.' }
    } elseif (($v -join ',') -ne 'celery,redis,1,1,1,4,1') { throw 'Backend runtime drift.' }
    Write-Host "Runtime flags verified: $Service"
}
function Assert-PersistedCompose {
    # Simulate a clean shell without starting any service. Compose must read the
    # persisted profile/flags from .env, not from this script's process overrides.
    $saved = @{}
    try {
        foreach ($key in $keys) {
            $saved[$key] = [Environment]::GetEnvironmentVariable($key,'Process')
            [Environment]::SetEnvironmentVariable($key,$null,'Process')
        }
        $raw = @(& docker compose config --format json)
        if ($LASTEXITCODE -ne 0) { throw 'Persisted Compose validation failed.' }
        try { $c = ConvertFrom-Json -InputObject ($raw -join "`n") } catch { throw 'Persisted Compose JSON could not be parsed.' }
        $services = @($c.services.PSObject.Properties.Name)
        foreach ($name in @('db','redis-cache','redis-broker','backend','celery-worker','frontend','keycloak','langflow')) {
            if ($name -notin $services) { throw 'Persisted Compose profiles incomplete.' }
        }
        if ('agent-worker' -in $services -or 'generation-worker' -in $services) { throw 'Persisted Compose profiles include legacy workers.' }
        foreach ($key in $keys) {
            if ($key -eq 'COMPOSE_PROFILES') { continue }
            if ($c.services.backend.environment.$key -cne $desired.$key) { throw "Persisted backend configuration drift: $key" }
        }
        if ($c.services.'celery-worker'.environment.RAG_TASK_EXECUTION_MODE -ne 'celery' -or $c.services.'celery-worker'.environment.RAG_DB_POOL -ne '0') { throw 'Persisted worker configuration drift.' }
    } finally {
        foreach ($key in $keys) {
            if ($null -eq $saved[$key]) { [Environment]::SetEnvironmentVariable($key,$null,'Process') }
            else { [Environment]::SetEnvironmentVariable($key,[string]$saved[$key],'Process') }
        }
    }
    Write-Host 'Fresh-session Compose profile and flag resolution verified.'
}
function Assert-Security {
    # Capture rendered configuration in memory. Never print it: it includes secrets.
    $raw = @(& docker @normal config --format json)
    if ($LASTEXITCODE -ne 0) { throw 'Compose configuration inspection failed.' }
    try { $c = ConvertFrom-Json -InputObject ($raw -join "`n") } catch { throw 'Rendered Compose JSON could not be parsed.' }
    foreach ($p in $c.services.PSObject.Properties) {
        $s = $p.Value
        if ($s.privileged -eq $true -or $s.network_mode -eq 'host') { throw 'Unsafe service configuration.' }
        foreach ($port in @($s.ports)) { if ($null -ne $port -and $port.host_ip -ne '127.0.0.1') { throw 'Non-loopback published port.' } }
        foreach ($mount in @($s.volumes)) { if ($null -ne $mount -and ([string]$mount.source -match 'docker\.sock|docker_engine')) { throw 'Docker socket mount detected.' } }
    }
    if ($c.networks.phase13_cache.internal -ne $true -or $c.networks.phase13_broker.internal -ne $true) { throw 'Internal Redis network configuration changed.' }
    if ($null -ne $c.services.backend.networks.phase13_broker) { throw 'Backend must not join broker network.' }
    if ($null -ne $c.services.'agent-worker' -or $null -ne $c.services.'generation-worker') { throw 'Legacy services enabled in normal profile.' }
    foreach ($name in @('backend','celery-worker')) {
        if ('no-new-privileges:true' -notin @($c.services.$name.security_opt) -and 'no-new-privileges=true' -notin @($c.services.$name.security_opt)) { throw 'Missing privilege restriction.' }
    }
    Write-Host 'Rendered Compose security checks passed.'
}
function Validate-Live {
    Assert-Mode
    Assert-Persisted
    Assert-PersistedCompose
    Assert-Security
    $v = @(Running)
    foreach ($service in @('db','redis-cache','redis-broker','keycloak','backend','celery-worker','frontend')) {
        if ($service -notin $v) { throw "Required service not running: $service" }
    }
    Assert-Flags 'backend' $false
    Assert-Flags 'celery-worker' $true
    foreach ($service in @('backend','celery-worker')) {
        $id = @(& docker @all ps -q $service)
        if ($LASTEXITCODE -ne 0 -or $id.Count -ne 1) { throw 'Expected one container per service.' }
        $opts = @(& docker inspect --format '{{range .HostConfig.SecurityOpt}}{{println .}}{{end}}' $id[0])
        if ($LASTEXITCODE -ne 0) { throw 'Runtime security inspection failed.' }

        $opts = @($opts | ForEach-Object { ([string]$_).Trim() })

        if ('no-new-privileges:true' -notin $opts -and 'no-new-privileges=true' -notin $opts) {
            throw "Runtime privilege restriction missing: $service"
        }

        $priv = @(& docker exec $id[0] grep NoNewPrivs /proc/1/status)
        if ($LASTEXITCODE -ne 0) {
            throw "Linux privilege inspection failed: $service"
        }

        if (($priv -join "`n") -notmatch '(?m)^NoNewPrivs:\s+1\s*$') {
            throw "Linux privilege restriction inactive: $service"
        }
        $netRaw = @(& docker inspect --format '{{json .NetworkSettings.Networks}}' $id[0])
        if ($LASTEXITCODE -ne 0) { throw 'Runtime network inspection failed.' }
        $nets = (ConvertFrom-Json -InputObject ($netRaw -join "`n")).PSObject.Properties.Name
        if ($service -eq 'backend' -and @($nets | Where-Object { $_ -like '*_phase13_broker' }).Count -ne 0) { throw 'Backend connected to broker network.' }
        if ($service -eq 'celery-worker' -and @($nets | Where-Object { $_ -like '*_phase13_broker' }).Count -ne 1) { throw 'Worker broker network missing.' }
        Write-Host "Runtime privilege and network checks verified: $service"
    }
    Wait-Http 'http://127.0.0.1:8200/api/health/ready/' $true
    Invoke-NativeDocker ($all + @('exec','-T','celery-worker','python','-m','core.worker_health'))
    Write-Host 'Optimized runtime validation passed.'
}
function Stop-Services {
    Assert-Mode
    Assert-Idle
    foreach ($group in @('frontend','langflow','celery-worker','backend','keycloak','redis-cache','redis-broker','db')) {
        if ($group -in @(Running)) { Invoke-NativeDocker ($all + @('stop',$group)) }
    }
}
function Start-Services([bool]$Reduced) {
    Assert-Mode
    Assert-Idle
    Assert-Persisted
    Apply-Session
    Assert-PersistedCompose
    Assert-Security
    $memory = Get-CimInstance Win32_OperatingSystem
    if ($memory.FreePhysicalMemory -lt 1048576) { Write-Warning 'Less than 1 GiB host RAM available; startup may be slow or fail.' }
    $v = @(Running)
    if ('celery-worker' -in $v) { Invoke-NativeDocker ($all + @('stop','celery-worker')) }
    if ($Reduced -and 'langflow' -in $v) { Invoke-NativeDocker ($all + @('stop','langflow')) }
    Invoke-NativeDocker ($normal + @('up','-d','--no-deps','--wait','--wait-timeout','180','db','redis-cache','redis-broker'))
    Invoke-NativeDocker ($normal + @('up','-d','--no-deps','keycloak'))
    Wait-Http 'http://127.0.0.1:8180/realms/rag-app/.well-known/openid-configuration' $false
    Invoke-NativeDocker ($normal + @('up','-d','--no-deps','backend'))
    Wait-Http 'http://127.0.0.1:8200/api/health/ready/' $true
    Invoke-NativeDocker ($normal + @('up','-d','--no-deps','celery-worker'))
    Invoke-NativeDocker ($normal + @('up','-d','--no-deps','frontend'))
    if (-not $Reduced) {
        Invoke-NativeDocker ($normal + @('up','-d','--no-deps','langflow'))
        Wait-Http 'http://127.0.0.1:7860/health' $false
    }
    # Worker delivery can be delayed while its dependencies initialize.
    $ok = $false
    for ($i=0;$i -lt 20;$i++) {
        & docker @all exec -T celery-worker python -m core.worker_health
        if ($LASTEXITCODE -eq 0) { $ok=$true; break }
        Start-Sleep -Seconds 3
    }
    if (-not $ok) { throw 'Worker activity not observed.' }
    Validate-Live
}
if ($Mode -eq 'Status') {
    Invoke-NativeDocker ($all + @('ps','-a'))
    Invoke-NativeDocker @('stats','--no-stream','--format','{{.Name}} | {{.CPUPerc}} | {{.MemUsage}}')
    return
}
if ($Mode -eq 'SelfTest') { Test-EnvMerge; return }
if ($Mode -eq 'Persist') { Persist-Settings; return }
# Inspect inherited session overrides before replacing them. Validate must detect drift.
if ($Mode -in @('Validate','Verify','Regression')) {
    foreach ($key in $keys) {
        $value = [Environment]::GetEnvironmentVariable($key,'Process')
        if ($null -ne $value -and $value -cne $desired.$key) { throw "Session configuration drift: $key" }
    }
    Assert-Persisted
    Apply-Session
    Validate-Live
    if ($Mode -eq 'Verify') {
        Test-EnvMerge
        Invoke-NativeDocker ($all + @('exec','-T','backend','python','-m','pip','check'))
        & "$PSScriptRoot/verify-health-and-logging.ps1" -Mode Smoke
        $dir = Join-Path $env:LOCALAPPDATA ('RagPlatform/phase13/batch08-' + (Get-Date -Format yyyyMMdd-HHmmssfff))
        New-Item -ItemType Directory -Path $dir | Out-Null
        & docker stats --no-stream --format '{{.Name}} | {{.CPUPerc}} | {{.MemUsage}}' | Set-Content -Encoding UTF8 (Join-Path $dir 'resources.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Resource report failed.' }
        Get-CimInstance Win32_OperatingSystem | Select-Object TotalVisibleMemorySize,FreePhysicalMemory,TotalVirtualMemorySize,FreeVirtualMemory | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $dir 'host-memory.json')
        Write-Host "Batch 8 verification passed. Reports: $dir"
    }
    if ($Mode -eq 'Regression') { & "$PSScriptRoot/verify-health-and-logging.ps1" -Mode Regression }
    return
}
Apply-Session
switch ($Mode) {
    'Stop' { Stop-Services }
    'Restart' { Assert-Persisted; Assert-Security; Stop-Services; Start-Services $false }
    'Start' { Start-Services $false }
    'LowMemory' { Start-Services $true }
}
