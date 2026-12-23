$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$results = @()

function New-Check {
    param(
        [string]$Name,
        [bool]$Passed
    )

    [PSCustomObject]@{
        Check = $Name
        Status = if ($Passed) { "PASS" } else { "FAIL" }
    }
}

Push-Location $root

try {
    Write-Host "RAG PLATFORM ENVIRONMENT CHECK"
    Write-Host "Repository: $root"

    foreach ($command in @("git", "docker", "ollama", "wsl")) {
        $available = [bool](Get-Command $command -ErrorAction SilentlyContinue)

        $results += New-Check `
            -Name "Command: $command" `
            -Passed $available
    }

    $sevenZip = Join-Path $env:ProgramFiles "7-Zip\7zFM.exe"

    $results += New-Check `
        -Name "7-Zip Manager" `
        -Passed (Test-Path -LiteralPath $sevenZip)

    $requiredFiles = @(
        ".env",
        ".env.example",
        "docker-compose.yml",
        "secrets/openai_api_key.txt",
        "secrets/langsmith_api_key.txt",
        "secrets/langfuse_public_key.txt",
        "secrets/langfuse_secret_key.txt",
        "secrets/langflow_api_key.txt"
    )

    foreach ($file in $requiredFiles) {
        $exists = Test-Path -LiteralPath $file -PathType Leaf

        $results += New-Check `
            -Name "File: $file" `
            -Passed $exists
    }

    $results += New-Check `
        -Name "Private media directory" `
        -Passed (Test-Path "backend/media" -PathType Container)

    if (Get-Command git -ErrorAction SilentlyContinue) {
        $tracked = @(git ls-files -- .env secrets/ backend/media/)
        $gitPassed = ($LASTEXITCODE -eq 0)

        $results += New-Check `
            -Name "Private files excluded from Git" `
            -Passed ($gitPassed -and $tracked.Count -eq 0)
    }

    if (Get-Command docker -ErrorAction SilentlyContinue) {
        docker compose config --quiet 2>$null

        $results += New-Check `
            -Name "Docker Compose configuration" `
            -Passed ($LASTEXITCODE -eq 0)

        docker info --format '{{.ServerVersion}}' 2>$null |
            Out-Null

        $results += New-Check `
            -Name "Docker daemon available" `
            -Passed ($LASTEXITCODE -eq 0)
    }

    if (Get-Command ollama -ErrorAction SilentlyContinue) {
        $models = @(ollama list 2>$null)
        $ollamaPassed = ($LASTEXITCODE -eq 0)

        foreach ($model in @(
            "llama3.2",
            "qwen2.5:3b",
            "granite-embedding:278m"
        )) {
            $pattern = "^" + [regex]::Escape($model)

            if ($model -notmatch ":") {
                $pattern += "(?::latest)?"
            }

            $pattern += "\s"

            $found = [bool]($models | Where-Object {
                $_ -match $pattern
            })

            $results += New-Check `
                -Name "Ollama model: $model" `
                -Passed ($ollamaPassed -and $found)
        }
    }

    $results | Format-Table -AutoSize

    $passed = @($results | Where-Object {
        $_.Status -eq "PASS"
    }).Count

    $failed = @($results | Where-Object {
        $_.Status -eq "FAIL"
    }).Count

    Write-Host "PASSED: $passed"
    Write-Host "FAILED: $failed"

    if ($failed -gt 0) {
        Write-Host "ENVIRONMENT CHECK: REVIEW REQUIRED"
        exit 1
    }

    Write-Host "ENVIRONMENT CHECK: PASS"
    exit 0
}
finally {
    Pop-Location
}
