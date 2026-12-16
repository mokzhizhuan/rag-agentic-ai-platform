param([Parameter(Mandatory)][ValidateSet('Live','Gate')][string]$Mode,
      [Parameter(Mandatory)][string]$ReportDirectory,
      [string]$RegressionDirectory,[string]$BackupDirectory,[string]$LiveDirectory,
      [string]$CiRunUrl,[string]$CiCommit,
      [switch]$ConfirmHostedCI,[switch]$ConfirmBrowserAcceptance,[switch]$ConfirmPrivateBackup)
. (Join-Path $PSScriptRoot '../release/common.ps1')
$files=@('live.json','worker.json','events.json','resources.txt','host-memory.json','runtime-resources.txt')
$candidate=Get-ReleaseCandidate -Committed
if ($candidate.branch -notin @('phase13-production-ai-engineering','phase15-ai-evaluation-quality')) { throw 'Unexpected optimized release branch.' }
if ($Mode -eq 'Live') {
    $dir=New-PrivateDirectory $ReportDirectory
    $reportRoot=Join-Path $env:LOCALAPPDATA 'RagPlatform/phase13'
    if (-not (Test-Path -LiteralPath $reportRoot)) { New-Item -ItemType Directory -Path $reportRoot | Out-Null }
    $before=@(Get-ChildItem -LiteralPath $reportRoot -Directory | Select-Object -ExpandProperty FullName)
    # Separate process prevents the strict release tooling scope affecting runtime.ps1.
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'runtime.ps1') -Mode Verify
    if ($LASTEXITCODE -ne 0) { throw 'Integrated runtime verification failed.' }
    $new=@(Get-ChildItem -LiteralPath $reportRoot -Directory | Where-Object {$_.FullName -notin $before})
    $smoke=@($new | Where-Object {$_.Name -like 'batch07-*'})
    $runtime=@($new | Where-Object {$_.Name -like 'batch08-*'})
    if ($smoke.Count -ne 1 -or $runtime.Count -ne 1) { throw 'Expected one new smoke and one runtime report. Do not run checks concurrently.' }
    foreach ($item in @($smoke[0],$runtime[0])) { Assert-NoReparse $item.FullName -Recursive }
    foreach ($file in @('live.json','worker.json','events.json','resources.txt')) {
        Copy-Item -LiteralPath (Join-Path $smoke[0].FullName $file) -Destination (Join-Path $dir $file)
    }
    Copy-Item -LiteralPath (Join-Path $runtime[0].FullName 'host-memory.json') -Destination (Join-Path $dir 'host-memory.json')
    Copy-Item -LiteralPath (Join-Path $runtime[0].FullName 'resources.txt') -Destination (Join-Path $dir 'runtime-resources.txt')
    # The original smoke treats Langflow as optional; normal-mode release requires it.
    $live=Get-Content -LiteralPath (Join-Path $dir 'live.json') -Raw | ConvertFrom-Json
    $probes=@($live.local_probes | Where-Object {$_.status -eq 'reachable'})
    if ($live.status -ne 'pass' -or $probes.Count -ne 3 -or @($probes.component | Sort-Object -Unique).Count -ne 3 -or 'langflow' -notin $probes.component) { throw 'Normal-mode dependency connectivity incomplete.' }
    Assert-SameCandidate $candidate (Get-ReleaseCandidate -Committed)
    $hashes=[ordered]@{}
    foreach ($file in $files) { $hashes[$file]=Get-ReleaseHash (Join-Path $dir $file) }
    Write-ReleaseJson (Join-Path $dir 'summary.json') ([ordered]@{schema='phase13-live-v1';status='pass';candidate=$candidate;runtime_verified=$true;created_utc=[DateTime]::UtcNow.ToString('o');files=$hashes})
    Write-Host "PHASE 13 LIVE EVIDENCE PASS: $dir"
    return
}
if (-not $ConfirmHostedCI -or -not $ConfirmBrowserAcceptance -or -not $ConfirmPrivateBackup) { throw 'Explicit hosted CI, browser and protected backup confirmations are required.' }
if ($CiCommit -cne $candidate.head -or $CiRunUrl -cnotmatch '^https://github\.com/mokzhizhuan/rag-agentic-ai-platform/actions/runs/[0-9]+(?:/attempts/[0-9]+)?$') { throw 'Supply the successful CI run URL and exact candidate commit.' }
if ((Get-ReleaseGit @('rev-parse','--verify',('refs/remotes/origin/'+$candidate.branch))) -ne $candidate.head) { throw 'Fetch/push and confirm the origin branch matches the candidate.' }
$evidence=Get-PrivatePath $RegressionDirectory
$backup=Get-PrivatePath $BackupDirectory
$liveDir=Get-PrivatePath $LiveDirectory
foreach ($path in @($evidence,$backup,$liveDir)) { Assert-NoReparse $path -Recursive }
$dir=New-PrivateDirectory $ReportDirectory
$work=Join-Path $dir '.work'; New-Item -ItemType Directory -Path $work | Out-Null
$null=Get-ReleaseAudit $work
$copy=Join-Path $work 'live'; New-Item -ItemType Directory -Path $copy | Out-Null
foreach ($file in ($files+@('summary.json'))) { Copy-Item -LiteralPath (Join-Path $liveDir $file) -Destination (Join-Path $copy $file) }
Write-ReleaseJson (Join-Path $work 'candidate.json') $candidate
Write-ReleaseJson (Join-Path $work 'attestation.json') ([ordered]@{ci_commit=$CiCommit;ci_run_url=$CiRunUrl;hosted_ci=$true;browser_acceptance=$true;private_backup=$true})
$gate=Invoke-Validation -Work $work -Operation @('phase13-gate') -Backup $backup -Evidence $evidence -TimeoutSeconds 1800
Assert-SameCandidate $candidate (Get-ReleaseCandidate -Committed)
if ($gate.status -ne 'pass') { throw 'Final gate did not pass.' }
Write-ReleaseJson (Join-Path $dir 'gate.json') $gate
Remove-Item -LiteralPath $work -Recurse -Force
$gate | ConvertTo-Json -Depth 12
Write-Host 'PHASE 13 FINAL GATE PASSED. Tag manually after reviewing limitations.'
