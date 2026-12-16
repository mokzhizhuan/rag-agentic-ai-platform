param([Parameter(Mandatory,Position=0)][string]$RegressionDirectory,
      [Parameter(Mandatory,Position=1)][string]$BackupDirectory,
      [Parameter(Mandatory)][switch]$ConfirmLiveAcceptance,
      [Parameter(Mandatory)][switch]$ConfirmPrivateBackup)
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not $ConfirmLiveAcceptance -or -not $ConfirmPrivateBackup) { throw 'Both operator confirmations required.' }
$candidate=Get-ReleaseCandidate -Committed
if ($candidate.branch -ne 'phase11-agentic-ai') { throw 'Use the Phase 13 final acceptance gate on the Phase 13 branch.' }
if ((Get-ReleaseGit @('rev-parse','--verify','refs/remotes/origin/phase11-agentic-ai')) -ne $candidate.head) { throw 'Branch not synchronized with local origin tracking ref; fetch/push first.' }
$evidence=Get-PrivatePath $RegressionDirectory; $backup=Get-PrivatePath $BackupDirectory
Assert-NoReparse $evidence -Recursive; Assert-NoReparse $backup -Recursive
$work=New-PrivateDirectory (Join-Path (Split-Path -Parent $evidence) ('phase11-gate-work-'+[Guid]::NewGuid().ToString('N')))
$null=Get-ReleaseAudit $work
Write-ReleaseJson (Join-Path $work 'candidate.json') $candidate
$report=Invoke-Validation -Work $work -Operation @('gate') -Backup $backup -Evidence $evidence -TimeoutSeconds 1800
Assert-SameCandidate $candidate (Get-ReleaseCandidate -Committed)
Remove-Item -LiteralPath $work -Recurse -Force
$report | ConvertTo-Json -Depth 10
Write-Host 'Release gate passed. Tag manually only after reviewing limitations.'
