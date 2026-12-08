param([Parameter(Mandatory,Position=0)][string]$CheckDirectory)
. (Join-Path $PSScriptRoot 'common.ps1')
$work=New-PrivateDirectory $CheckDirectory
# No Django commands, live DB operations, tags or service changes in this check.
$plan=Get-ReleasePlan $work
if (@($plan.unit).Count -ne 2 -or @($plan.django).Count -ne 5 -or @($plan.frontend_groups).Count -ne 4) { throw 'Regression plan is incomplete.' }
$expected=@('with space','embedded"quote','trailing\','slashes\\"quote','')
$raw = Invoke-ReleasePython -Work $work -PythonArgs (@('-c','import json,sys; print(json.dumps(sys.argv[1:]))')+$expected)
$actual = ConvertFrom-Json -InputObject $raw
Write-Host ("Expected arguments: " + $expected.Count + "; Actual arguments: " + $actual.Count)
Write-Host ("Returned JSON: " + $raw)
if ($actual.Count -ne $expected.Count) { throw 'Native argument count mismatch.' }
for ($i=0;$i -lt $expected.Count;$i++) { if ($actual[$i] -cne $expected[$i]) { throw 'Native argument quoting mismatch.' } }
$binary=Join-Path $work 'binary-check.bin'
Invoke-ReleasePython -Work $work -PythonArgs @('-c','import sys; sys.stdout.buffer.write(bytes(range(256)))') -OutputFile $binary
$bytes=[IO.File]::ReadAllBytes($binary)
if ($bytes.Length -ne 256) { throw 'Binary stream length mismatch.' }
for ($i=0;$i -lt 256;$i++) { if ($bytes[$i] -ne $i) { throw 'Binary stream corruption.' } }
$null=Get-ReleaseCandidate
$audit=Get-ReleaseAudit $work
Write-Host ('Tracked files scanned: '+$audit.tracked_files)
Write-Host 'POWERSHELL / DOCKER PYTHON PREFLIGHT PASS'
