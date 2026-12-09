param([Parameter(Mandatory,Position=0)][ValidateSet('create','verify')][string]$Operation,
      [Parameter(Mandatory,Position=1)][string]$Directory,
      [Parameter(Mandatory)][switch]$ConfirmPrivateDestination)
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not $ConfirmPrivateDestination) { throw 'Confirm a protected local destination and trusted own backup.' }
$databases=@('ragdb','keycloak')
function Get-Inspect([string]$Id) { return (Invoke-ReleaseNative -Command @('docker','inspect','--format','{{json .}}',$Id) -TimeoutSeconds 30 | ConvertFrom-Json) }
function Invoke-SourceSql([string]$Db,[string]$Sql,[string]$OutputFile) {
    if ($Db -notin $databases) { throw 'Unexpected source database.' }
    $cmd=@('docker','compose','exec','-T','db','sh','-ec','printf "%s\n" "$2" | psql -X -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1"','sh',$Db,$Sql)
    $parameters=@{Command=$cmd;TimeoutSeconds=180}
    if ($OutputFile) { $parameters.OutputFile=$OutputFile }
    Invoke-ReleaseNative @parameters
}
function Assert-Quiescent {
    $running=(Invoke-ReleaseNative -Command @('docker','compose','--profile','*','ps','--status','running','--services') -TimeoutSeconds 30).Trim()
    if ($running -ne 'db') { throw 'Only db may be running. Stop application writers and frontend first.' }
    $backend=Get-Inspect (Get-ServiceId 'backend')
    if ($backend.State.Running -or @($backend.Config.Env | Where-Object {$_ -eq 'POSTGRES_HOST=db'}).Count -ne 1 -or @($backend.Config.Env | Where-Object {($_ -like 'POSTGRES_DB=*' -and $_ -ne 'POSTGRES_DB=ragdb') -or ($_ -like 'MEDIA_ROOT=*' -and $_ -ne 'MEDIA_ROOT=/app/media')}).Count -gt 0) { throw 'Unexpected backend DB or media configuration.' }
    if ((Invoke-SourceSql 'ragdb' 'SELECT current_database();').Trim() -ne 'ragdb') { throw 'Wrong source database.' }
    $active=ConvertFrom-Json -InputObject (Invoke-SourceSql 'ragdb' $plan.sql.ACTIVE)
    if ($active.Count -ne $plan.idle_count -or @($active | Where-Object {$_ -ne 0}).Count -gt 0) { throw 'Active application records remain.' }
    if ((Invoke-SourceSql 'ragdb' $plan.sql.CLIENTS).Trim() -ne '0') { throw 'Other PostgreSQL client sessions remain.' }
}
function Write-Snapshot([string]$Target,[string]$Container) {
    New-Item -ItemType Directory -Path $Target | Out-Null
    foreach ($db in $databases) {
        $queries=[ordered]@{tables=$plan.sql.TABLES;extensions=$plan.sql.EXTENSIONS}
        if ($db -eq 'ragdb') { $queries['vector']=$plan.sql.VECTOR; $queries['cosine']=$plan.cosine; $queries['media']=$plan.sql.MEDIA }
        foreach ($key in $queries.Keys) {
            $file=Join-Path $Target ($db+'-'+$key+'.txt')
            if ($Container) {
                if ($Container -notmatch '^[a-f0-9]{12,64}$') { throw 'Invalid restore container identity.' }
                Invoke-ReleaseNative -Command @('docker','exec',$Container,'sh','-ec','printf "%s\n" "$2" | psql -X -qAt -v ON_ERROR_STOP=1 -U postgres -d "$1"','sh',$db,$queries[$key]) -OutputFile $file -TimeoutSeconds 180
            } else { Invoke-SourceSql $db $queries[$key] $file }
        }
    }
}
if ($Operation -eq 'create') {
    $candidate=Get-ReleaseCandidate -Committed
    $dest=New-PrivateDirectory $Directory
    $work=Join-Path $dest '.capture'; New-Item -ItemType Directory -Path $work | Out-Null
    $null=Get-ReleaseAudit $work; $plan=if ($candidate.branch -eq 'phase15-ai-evaluation-quality') { Invoke-Validation -Work $work -Operation @('plan-phase15') } else { Get-ReleasePlan $work }
    Assert-Quiescent
    foreach ($path in @('.env','secrets','backend/media')) { Assert-NoReparse (Join-Path $script:ReleaseRoot $path) -Recursive }
    Write-Snapshot (Join-Path $work 'before')
    $dbInfo=Get-Inspect (Get-ServiceId 'db'); $lfInfo=Get-Inspect (Get-ServiceId 'langflow')
    if (-not $dbInfo.State.Running -or $lfInfo.State.Running -or $dbInfo.Image -notmatch '^sha256:[a-f0-9]{64}$' -or $lfInfo.Image -notmatch '^sha256:[a-f0-9]{64}$') { throw 'Unexpected DB or Langflow state/image.' }
    $mounts=@($lfInfo.Mounts | Where-Object {$_.Destination -eq '/app/langflow' -and $_.Type -eq 'volume'})
    if ($mounts.Count -ne 1 -or $mounts[0].Name -notmatch '^[A-Za-z0-9][A-Za-z0-9_.-]*$') { throw 'Expected existing Langflow named volume.' }
    $volume=$mounts[0].Name
    $null=Invoke-ReleaseNative -Command @('docker','volume','inspect',$volume) -TimeoutSeconds 30
    if ((Invoke-ReleaseNative -Command @('docker','ps','--filter',('volume='+$volume),'--quiet') -TimeoutSeconds 30).Trim()) { throw 'A running container still mounts Langflow volume.' }
    Invoke-ReleaseNative -Command @('git','archive','--format=zip','HEAD') -OutputFile (Join-Path $dest 'source.zip') -TimeoutSeconds 120
    foreach ($db in $databases) {
        Write-Host ('Backing up '+$db)
        Invoke-ReleaseNative -Command @('docker','compose','exec','-T','db','sh','-ec','exec pg_dump -Fc --no-owner --no-acl -U "$POSTGRES_USER" -d "$1"','sh',$db) -OutputFile (Join-Path $dest ($db+'.dump'))
    }
    $null=Invoke-Validation -Work $dest -Operation @('archive-host') -TimeoutSeconds 1800
    Invoke-ReleaseNative -Command @('docker','run','--rm','--pull','never','--network','none','--user','0:0','--mount',('type=volume,src='+$volume+',dst=/backup-data,readonly'),'--entrypoint','tar',$lfInfo.Image,'-C','/backup-data','-cf','-','.') -OutputFile (Join-Path $dest 'langflow.tar')
    Assert-Quiescent
    Write-Snapshot (Join-Path $work 'after')
    Assert-SameCandidate $candidate (Get-ReleaseCandidate -Committed)
    Write-ReleaseJson (Join-Path $dest 'capture-meta.json') ([ordered]@{source=$candidate;postgres_image=$dbInfo.Image;langflow_image=$lfInfo.Image})
    $manifest=Invoke-Validation -Work $dest -Operation @('capture-manifest') -TimeoutSeconds 1800
    Assert-Quiescent; Assert-SameCandidate $candidate (Get-ReleaseCandidate -Committed)
    Write-ReleaseJson (Join-Path $dest 'manifest.json') $manifest
    # Only remove scratch files created by this invocation. Payloads are never removed.
    Remove-Item -LiteralPath $work -Recurse -Force
    Remove-Item -LiteralPath (Join-Path $dest 'capture-meta.json')
    Write-Host 'BACKUP CAPTURE PASS; isolated PostgreSQL restore remains required.'
} else {
    $dest=Get-PrivatePath $Directory
    if (Test-Path -LiteralPath (Join-Path $dest 'restore-report.json')) { throw 'Restore report already exists; preserve it.' }
    Assert-NoReparse $dest -Recursive
    $work=New-PrivateDirectory (Join-Path (Split-Path -Parent $dest) ('phase11-restore-work-'+[Guid]::NewGuid().ToString('N')))
    $plan=Get-ReleasePlan $work
    $manifest=Invoke-Validation -Work $work -Operation @('verify-before-restore') -Backup $dest -TimeoutSeconds 1800
    $image=$manifest.postgres_image
    if ($image -notmatch '^sha256:[a-f0-9]{64}$') { throw 'Invalid image identity.' }
    $null=Invoke-ReleaseNative -Command @('docker','image','inspect',$image) -TimeoutSeconds 30
    $name='rag-release-verify-'+[Guid]::NewGuid().ToString('N')
    $cid=(Invoke-ReleaseNative -Command @('docker','run','--detach','--rm','--pull','never','--network','none','--name',$name,'--label','rag-platform.release-verification=true','-e','POSTGRES_HOST_AUTH_METHOD=trust','-e','POSTGRES_USER=postgres','-e','POSTGRES_DB=postgres',$image) -TimeoutSeconds 120).Trim()
    if ($cid -notmatch '^[a-f0-9]{12,64}$') { throw ('Unexpected restore identity; inspect disposable container '+$name) }
    try {
        $inspect=Get-Inspect $cid
        if ($inspect.Name -ne ('/'+$name) -or $inspect.HostConfig.NetworkMode -ne 'none' -or ($null -ne $inspect.HostConfig.PortBindings -and @($inspect.HostConfig.PortBindings.PSObject.Properties).Count -gt 0) -or $inspect.HostConfig.Binds -or @($inspect.Mounts | Where-Object {$_.Type -ne 'volume' -or $_.Destination -ne '/var/lib/postgresql/data'}).Count -gt 0) { throw 'Restore target not isolated.' }
        $ready=$false
        for ($i=0;$i -lt 60;$i++) {
            try { $null=Invoke-ReleaseNative -Command @('docker','exec',$cid,'pg_isready','-h','127.0.0.1','-U','postgres') -TimeoutSeconds 10; $ready=$true; break } catch { Start-Sleep -Seconds 2 }
        }
        if (-not $ready) { throw 'Isolated PostgreSQL not ready.' }
        foreach ($db in $databases) {
            Write-Host ('Restoring isolated '+$db)
            $null=Invoke-ReleaseNative -Command @('docker','exec',$cid,'createdb','-U','postgres','-T','template0',$db) -TimeoutSeconds 60
            $remote='/tmp/'+$db+'.dump'
            $null=Invoke-ReleaseNative -Command @('docker','cp',(Join-Path $dest ($db+'.dump')),($cid+':'+$remote))
            $null=Invoke-ReleaseNative -Command @('docker','exec',$cid,'pg_restore','--exit-on-error','--no-owner','--no-acl','-U','postgres','-d',$db,$remote)
            $null=Invoke-ReleaseNative -Command @('docker','exec',$cid,'rm','--',$remote) -TimeoutSeconds 30
        }
        Write-Snapshot (Join-Path $work 'restored') $cid
    } finally {
        $null=Invoke-ReleaseNative -Command @('docker','stop','--time','10',$cid) -TimeoutSeconds 60
    }
    if ((Invoke-ReleaseNative -Command @('docker','ps','--all','--filter',('id='+$cid),'--quiet') -TimeoutSeconds 30).Trim()) { throw 'Disposable restore container cleanup not confirmed.' }
    $report=Invoke-Validation -Work $work -Operation @('restored-report') -Backup $dest -TimeoutSeconds 1800
    Write-ReleaseJson (Join-Path $dest 'restore-report.json') $report
    Remove-Item -LiteralPath $work -Recurse -Force
    Write-Host 'ISOLATED RESTORE PASS; original Compose DB was not targeted.'
}
