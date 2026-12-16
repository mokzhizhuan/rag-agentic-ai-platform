param([Parameter(Mandatory,Position=0)][string]$ReportDirectory,[string]$HistoricalBundle)
. (Join-Path $PSScriptRoot 'common.ps1')
$reportDir=New-PrivateDirectory $ReportDirectory
$work=Join-Path $reportDir '.work'; New-Item -ItemType Directory -Path $work | Out-Null
$summaryPath=Join-Path $reportDir 'summary.json'
$report=[ordered]@{schema='release-regression-v1';created_utc=[DateTime]::UtcNow.ToString('o');status='incomplete';suites=@();test_executions=0;orchestrator='powershell-docker-python'}
Write-ReleaseJson $summaryPath $report
function Assert-ReleaseDb {
    $result=Invoke-ReleaseNative -Command (@($plan.backend)+@('manage.py','shell','-c',$plan.preflight)) -TimeoutSeconds 60
    $lines=@($result -split '\r?\n' | Where-Object {$_.StartsWith('RELEASE_DB=')})
    if ($lines.Count -ne 1) { throw 'Database preflight marker missing.' }
    $values=ConvertFrom-Json -InputObject ($lines[0].Substring(11))
    if ($values.Count -ne 3 -or $values[0] -ne 'ragdb' -or $values[1] -ne 'test_ragdb' -or $values[2] -isnot [bool] -or $values[2]) { throw 'Expected ragdb and absent test_ragdb; refusing to reuse an existing database.' }
}
function Assert-ReleaseIdle {
    $result=Invoke-ReleaseNative -Command (@($plan.backend)+@('manage.py','shell','-c',$plan.idle)) -TimeoutSeconds 60
    $lines=@($result -split '\r?\n' | Where-Object {$_.StartsWith('RELEASE_IDLE=')})
    if ($lines.Count -ne 1) { throw 'Idle preflight marker missing.' }
    $values=ConvertFrom-Json -InputObject ($lines[0].Substring(13))
    if ($values.Count -ne $plan.idle_count -or @($values | Where-Object {$_ -ne 0}).Count -ne 0) { throw 'Active runs, approvals, jobs or documents remain.' }
}
function Invoke-Suite([string]$Label,[string[]]$Command,[string]$Kind,[int]$TimeoutSeconds=1800,[switch]$OfflineTests) {
    $report['current_suite']=$Label; Write-ReleaseJson $summaryPath $report
    Write-Host ('Running '+$Label+' ...')
    $log=Join-Path $reportDir ($Label+'.log')
    if ($OfflineTests) {
        $testArgs = @('-m','unittest','discover','-s','scripts/release','-p','test_*.py')
        if ($Label -eq 'phase13-runtime-source') { $testArgs = @('-m','unittest','discover','-s','scripts/operations','-p','runtime_source_test.py') }
        Invoke-ReleasePython -Work $work -PythonArgs $testArgs -OutputFile $log -CombineLog -TimeoutSeconds $TimeoutSeconds
    } else {
        Invoke-ReleaseNative -Command $Command -OutputFile $log -CombineLog -TimeoutSeconds $TimeoutSeconds
    }
    $count=$null; if ($Kind) { $count=Get-LogCount $log $Kind; $report['test_executions']+=$count }
    $report['suites']+=@([ordered]@{suite=$Label;status='pass';tests=$count;log=($Label+'.log');sha256=(Get-ReleaseHash $log)})
    Write-ReleaseJson $summaryPath $report
    Write-Host ($Label+': PASS'+$(if ($null -ne $count) {' ('+$count+' tests)'}))
}
try {
    $report['candidate']=Get-ReleaseCandidate
    $report['source_audit']=Get-ReleaseAudit $work
    $phase16 = $report['candidate'].branch -eq 'phase16-unified-ai-platform'
    $phase15 = $report['candidate'].branch -eq 'phase15-ai-evaluation-quality'
    $phase13 = $phase16 -or $phase15 -or $report['candidate'].branch -eq 'phase13-production-ai-engineering'
    if ($phase13) {
        $report['candidate']=Get-ReleaseCandidate -Committed
        $report['schema']=if ($phase16) {'phase16-regression-v1'} elseif ($phase15) {'phase15-regression-v1'} else {'phase13-regression-v1'}
        $plan=Invoke-Validation -Work $work -Operation @($(if ($phase16) {'plan-phase16'} elseif ($phase15) {'plan-phase15'} else {'plan-phase13'}))
    } else { $plan=Get-ReleasePlan $work }
    Write-ReleaseJson $summaryPath $report
    Invoke-Suite 'compose-config' @('docker','compose','config','--quiet') '' 60
    Assert-ReleaseDb; Assert-ReleaseIdle
    Invoke-Suite -Label 'release-tooling' -Kind 'python' -TimeoutSeconds 180 -OfflineTests
    if ($phase13) {
        Invoke-Suite -Label 'phase13-runtime-source' -Kind 'python' -TimeoutSeconds 180 -OfflineTests
        Invoke-Suite 'dependency-check' (@($plan.backend)+@('-m','pip','check')) '' 120
        $target = '/tmp/phase10-9-7E-8I-integrated-bundle-v2.json'
        if ($HistoricalBundle) {
            $source=Get-Item -LiteralPath $HistoricalBundle
            if ($source.PSIsContainer) { throw 'HistoricalBundle must be a file.' }
            $null=Invoke-ReleaseNative -Command @('docker','compose','cp',$source.FullName,('backend:'+$target)) -TimeoutSeconds 120
        } else {
            try { $null=Invoke-ReleaseNative -Command @('docker','compose','exec','-T','backend','test','-f',$target) -TimeoutSeconds 30 } catch {
                $source=Join-Path $env:USERPROFILE 'Downloads/RAG-Platform-Backups/private-evaluation-fixtures/phase10-9-7E-8I-integrated-bundle-v2.json'
                if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw 'Approved private historical fixture missing; supply -HistoricalBundle.' }
                $null=Invoke-ReleaseNative -Command @('docker','compose','cp',$source,('backend:'+$target)) -TimeoutSeconds 120
            }
        }
        $fingerprint = "import json; from pathlib import Path; from ai_frameworks.evaluation.management.commands.import_evaluation import APPROVED_V2_SHA256,fingerprint; p=Path('$target'); b=json.loads(p.read_text(encoding='utf-8-sig')); raise SystemExit(0 if fingerprint(b)==APPROVED_V2_SHA256 else 1)"
        Invoke-Suite 'historical-fixture-fingerprint' (@($plan.backend)+@('manage.py','shell','--no-imports','-c',$fingerprint)) '' 120
    }
    foreach ($group in $plan.unit) { Invoke-Suite $group.label (@($plan.backend)+@('-m','unittest')+@($group.modules)) 'python' }
    foreach ($group in $plan.django) {
        Assert-ReleaseDb; Assert-ReleaseIdle
        Invoke-Suite $group.label (@($plan.backend)+@('manage.py','test')+@($group.modules)+@('--verbosity','1')) 'python'
        Assert-ReleaseDb
    }
    Invoke-Suite 'django-check' (@($plan.backend)+@('manage.py','check')) '' 120
    Invoke-Suite 'migration-check' (@($plan.backend)+@('manage.py','makemigrations','--check','--dry-run')) '' 120
    foreach ($group in $plan.frontend_groups) {
        $name=$group.name
        Invoke-Suite ('compile-'+$name) (@($plan.frontend)+@('npx','--no-install','tsc','-p',('tsconfig.'+$name+'-test.json'))) '' 180
        $marker="require('node:fs').writeFileSync('$($group.build)/package.json', JSON.stringify({type:'commonjs'}))"
        Invoke-Suite ('marker-'+$name) (@($plan.frontend)+@('node','-e',$marker)) '' 60
        $tests=@($group.tests | ForEach-Object {'tests/'+$_})
        Invoke-Suite ('frontend-'+$name) (@($plan.frontend)+@('node','--test')+$tests) 'node' 180
    }
    Assert-ReleaseDb; Assert-ReleaseIdle
    Invoke-Suite 'frontend-build' (@($plan.frontend)+@('npm','run','build')) '' 300
    if ($phase13) { Assert-SameCandidate $report['candidate'] (Get-ReleaseCandidate -Committed) } else { Assert-SameCandidate $report['candidate'] (Get-ReleaseCandidate) }
    $report['status']='pass'
    Write-ReleaseJson $summaryPath $report
    Write-Host ('RELEASE REGRESSION PASS: '+$report['test_executions']+' test executions')
} catch {
    $report['status']='failed'; $report['error']=$_.Exception.Message
    Write-ReleaseJson $summaryPath $report
    throw
}
