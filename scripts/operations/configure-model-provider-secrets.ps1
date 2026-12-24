# Stores hosted model provider keys as Docker secret files.
#   All providers:  configure-model-provider-secrets.ps1
#   Some of them:   configure-model-provider-secrets.ps1 -Only mistral,cohere
param([string[]]$Only = @())

$ErrorActionPreference = 'Stop'
$providers = @('gemini', 'groq', 'openrouter', 'mistral', 'cohere', 'nvidia', 'sambanova', 'claude')
$Only = @($Only | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ })
$unknown = @($Only | Where-Object { $_ -notin $providers })
if ($unknown.Count) {
    throw "Unknown provider: $($unknown -join ', '). Choose from: $($providers -join ', ')."
}
$repository = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..\..')).FullName
$directory = Join-Path $repository 'secrets'
New-Item -ItemType Directory -Force -Path $directory | Out-Null
$utf8 = New-Object System.Text.UTF8Encoding($false)

foreach ($provider in $providers) {
    $file = Join-Path $directory ($provider + '_api_key.txt')
    if ($Only.Count -and $provider -notin $Only) {
        # Docker Compose needs every secret file to exist. An empty file means not configured.
        if (-not (Test-Path -LiteralPath $file)) {
            [System.IO.File]::WriteAllText($file, '', $utf8)
        }
        continue
    }
    $key = Read-Host "Enter replacement $provider API key (Enter keeps the existing key)" -AsSecureString
    try {
        if ($key.Length -eq 0) {
            if (-not (Test-Path -LiteralPath $file)) {
                [System.IO.File]::WriteAllText($file, '', $utf8)
            }
            continue
        }
        $pointer = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($key)
        try {
            $value = [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer).Trim()
            if ($value -notmatch '^[!-~]{1,8192}$') {
                throw "$provider API key contains invalid characters or is too long."
            }
            [System.IO.File]::WriteAllText($file, $value, $utf8)
        } finally {
            [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
            Remove-Variable -Name value -ErrorAction SilentlyContinue
        }
    } finally {
        $key.Dispose()
    }
}
