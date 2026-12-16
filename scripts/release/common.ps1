# PowerShell 5.1 host orchestration; Python validation runs in a disposable offline container.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$script:ReleaseRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$script:ReleaseImage = $null
$script:Utf8 = New-Object System.Text.UTF8Encoding($false)

function ConvertTo-WindowsArgument([string]$Value) {
    # CommandLineToArgvW/MSVCRT quoting: preserve embedded quotes and trailing slashes.
    return '"' + [regex]::Replace([regex]::Replace($Value, '(\\*)"', '$1$1\"'), '(\\+)$', '$1$1') + '"'
}
function Invoke-ReleaseNative {
    param([Parameter(Mandatory)][AllowEmptyString()][string[]]$Command, [string]$OutputFile, [switch]$CombineLog, [string]$FailureLog, [int]$TimeoutSeconds=1800)
    if ($Command.Count -lt 1 -or $Command[0] -notin @('git','docker')) { throw 'Unexpected native command.' }
    if ($CombineLog -and -not $OutputFile) { throw 'Combined log requires a file.' }
    $exe = (Get-Command ($Command[0] + '.exe') -CommandType Application -ErrorAction Stop).Source
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $exe
    $quoted=@()
    for ($i=1;$i -lt $Command.Count;$i++) { $quoted+=@(ConvertTo-WindowsArgument $Command[$i]) }
    $psi.Arguments = ($quoted -join ' ')
    $psi.WorkingDirectory = $script:ReleaseRoot
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    $out = $null; $err = $null; $started = $false
    try {
        if ($OutputFile) { $out = [IO.File]::Open($OutputFile,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::Read) }
        else { $out = New-Object IO.MemoryStream }
        $err = New-Object IO.MemoryStream
        if (-not $proc.Start()) { throw 'Native command did not start.' }; $started = $true
        $outTask = $proc.StandardOutput.BaseStream.CopyToAsync($out)
        $errTask = $proc.StandardError.BaseStream.CopyToAsync($err)
        $proc.StandardInput.Close()
        if (-not $proc.WaitForExit($TimeoutSeconds*1000)) { throw 'Native command timed out. Verify any remote Docker process has stopped before retrying.' }
        [void]$outTask.GetAwaiter().GetResult(); [void]$errTask.GetAwaiter().GetResult()
        if ($CombineLog) { $out.WriteByte(10); $err.Position=0; $err.CopyTo($out) }
        $out.Flush()
        if ($proc.ExitCode -ne 0) {
            if ($FailureLog -and -not [IO.File]::Exists($FailureLog)) { [IO.File]::WriteAllBytes($FailureLog,$err.ToArray()) }
            throw ('{0} failed (exit {1}). Inspect the selected private log, if present.' -f $Command[0],$proc.ExitCode)
        }
        if (-not $OutputFile) { return $script:Utf8.GetString($out.ToArray()) }
    } finally {
        if ($started -and -not $proc.HasExited) { try { $proc.Kill(); $proc.WaitForExit() } catch {} }
        if ($out) { $out.Dispose() }; if ($err) { $err.Dispose() }; $proc.Dispose()
    }
}
function Get-ReleaseGit([string[]]$GitArgs) { return (Invoke-ReleaseNative -Command (@('git')+$GitArgs)).Trim() }
function Get-ReleaseCandidate([switch]$Committed) {
    $status = Invoke-ReleaseNative -Command @('git','status','--porcelain','--untracked-files=normal')
    foreach ($line in ($status -split '\r?\n')) {
        if (-not $line) { continue }
        if ($Committed -or $line.Length -lt 2 -or $line.StartsWith('??') -or $line[1] -ne ' ' -or $line.Substring(0,2) -in @('DD','AU','UD','UA','DU','AA','UU')) { throw 'Unstaged/untracked/conflicting files or uncommitted source. Inspect git status.' }
    }
    $branch = Get-ReleaseGit @('branch','--show-current')
    if ($branch -notin @('phase11-agentic-ai','phase13-production-ai-engineering','phase15-ai-evaluation-quality','phase16-unified-ai-platform')) { throw 'Unexpected release branch.' }
    $head = Get-ReleaseGit @('rev-parse','HEAD'); $tree = Get-ReleaseGit @('write-tree')
    if ($head -notmatch '^[a-f0-9]{40,64}$' -or $tree -notmatch '^[a-f0-9]{40,64}$') { throw 'Invalid Git identity.' }
    return [ordered]@{head=$head;tree=$tree;branch=$branch}
}
function Assert-SameCandidate($Before,$After) {
    foreach ($field in @('head','tree','branch')) { if ($Before[$field] -ne $After[$field]) { throw 'Git candidate changed during release operation.' } }
}
function Assert-NoReparse([string]$Path,[switch]$Recursive) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse point encountered; inspect privately.' }
    if ($Recursive -and $item.PSIsContainer) {
        foreach ($child in $item.GetFileSystemInfos()) { Assert-NoReparse $child.FullName -Recursive }
    }
}
function Get-PrivatePath([string]$Path) {
    if (-not [IO.Path]::IsPathRooted($Path)) { throw 'Use an absolute private directory path.' }
    $full = [IO.Path]::GetFullPath($Path)
    $root = $script:ReleaseRoot.TrimEnd([char[]]@('\','/'))
    if ($full.TrimEnd([char[]]@('\','/')) -ieq $root -or $full.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Report/backup must be outside repository.' }
    if ($full.Contains(',') -or $script:ReleaseRoot.Contains(',')) { throw 'Docker bind path cannot contain commas.' }
    $ancestor = $full
    while ($ancestor) {
        if (Test-Path -LiteralPath $ancestor) { Assert-NoReparse $ancestor }
        $parent = Split-Path -Parent $ancestor
        if (-not $parent -or $parent -eq $ancestor) { break }; $ancestor=$parent
    }
    return $full
}
function New-PrivateDirectory([string]$Path) {
    $full = Get-PrivatePath $Path
    if (Test-Path -LiteralPath $full) { throw 'Destination already exists; choose a new directory.' }
    New-Item -ItemType Directory -Path $full -ErrorAction Stop | Out-Null
    return $full
}
function Write-ReleaseJson([string]$Path,$Value) {
    $text = ConvertTo-Json -InputObject $Value -Depth 50
    $temp = $Path+'.tmp'
    [IO.File]::WriteAllText($temp,$text+"`n",$script:Utf8)
    if ([IO.File]::Exists($Path)) { [IO.File]::Replace($temp,$Path,[NullString]::Value) } else { [IO.File]::Move($temp,$Path) }
}
function Get-ReleaseHash([string]$Path) { return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }
function Get-ServiceId([string]$Service) {
    $id=(Invoke-ReleaseNative -Command @('docker','compose','ps','--all','--quiet',$Service)).Trim()
    if ($id -notmatch '^[a-f0-9]{12,64}$') { throw ('Expected one existing container: '+$Service) }; return $id
}
function Get-ReleaseImage {
    if (-not $script:ReleaseImage) {
        $script:ReleaseImage=(Invoke-ReleaseNative -Command @('docker','inspect','--format','{{.Image}}',(Get-ServiceId 'backend'))).Trim()
        if ($script:ReleaseImage -notmatch '^sha256:[a-f0-9]{64}$') { throw 'Unexpected backend image identity.' }
    }
    return $script:ReleaseImage
}
function Invoke-ReleasePython {
    param([string]$Work,[string[]]$PythonArgs,[string]$Backup,[string]$Evidence,[string]$OutputFile,[switch]$CombineLog,[int]$TimeoutSeconds=180)
    $argsList=@('docker','run','--rm','--pull','never','--network','none','--read-only','--tmpfs','/tmp:rw,nosuid,nodev','--cap-drop','ALL','--security-opt','no-new-privileges','--mount',('type=bind,src='+$script:ReleaseRoot+',dst=/repo,readonly'),'--mount',('type=bind,src='+$Work+',dst=/work'),'--workdir','/repo','--entrypoint','python')
    if ($Backup) { $argsList+=@('--mount',('type=bind,src='+$Backup+',dst=/backup,readonly')) }
    if ($Evidence) { $argsList+=@('--mount',('type=bind,src='+$Evidence+',dst=/evidence,readonly')) }
    $argsList+=@((Get-ReleaseImage),'-B')+$PythonArgs
    $params=@{Command=$argsList;TimeoutSeconds=$TimeoutSeconds;FailureLog=(Join-Path $Work 'docker-python-error.log')}
    if ($OutputFile) { $params.OutputFile=$OutputFile }; if ($CombineLog) { $params.CombineLog=$true }
    Invoke-ReleaseNative @params
}
function Invoke-Validation {
    param([string]$Work,[string[]]$Operation,[string]$Backup,[string]$Evidence,[int]$TimeoutSeconds=180)
    $output=Invoke-ReleasePython -Work $Work -PythonArgs (@('/repo/scripts/release/docker_validation.py')+$Operation) -Backup $Backup -Evidence $Evidence -TimeoutSeconds $TimeoutSeconds
    return ($output | ConvertFrom-Json)
}
function Get-ReleaseAudit([string]$Work) {
    $tracked=Join-Path $Work 'tracked.bin'
    Invoke-ReleaseNative -Command @('git','ls-files','-z') -OutputFile $tracked
    $audit=Invoke-Validation -Work $Work -Operation @('audit')
    Write-ReleaseJson (Join-Path $Work 'source-audit.json') $audit
    if (@($audit.private_paths).Count -gt 0 -or @($audit.credential_candidates).Count -gt 0) { throw 'Potential private data; inspect the private .work/.capture/source-audit.json (locations only).' }
    return $audit
}
function Get-ReleasePlan([string]$Work) { return (Invoke-Validation -Work $Work -Operation @('plan')) }
function Get-LogCount([string]$Path,[string]$Kind) {
    $body=[IO.File]::ReadAllText($Path,$script:Utf8)
    if ($Kind -eq 'python') {
        $m=[regex]::Match($body,'(?m)^Ran (\d+) tests? in ')
        if (-not $m.Success -or $body -notmatch '(?m)^OK\s*$') { throw 'Python summary missing or includes skips/failures.' }; $count=[int]$m.Groups[1].Value
    } elseif ($Kind -eq 'node') {
        $counts=@{}; foreach ($m in [regex]::Matches($body,'(?m)^# (tests|pass|fail|cancelled|skipped|todo) (\d+)\s*$')) { $counts[$m.Groups[1].Value]=[int]$m.Groups[2].Value }
        if ($counts.Count -ne 6 -or $counts.tests -ne $counts.pass -or $counts.fail -or $counts.cancelled -or $counts.skipped -or $counts.todo) { throw 'Node summary missing or not fully passing.' }; $count=$counts.tests
    } else { throw 'Unknown test summary type.' }
    if ($count -le 0) { throw 'No tests executed.' }; return $count
}
