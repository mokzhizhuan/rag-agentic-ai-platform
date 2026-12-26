<#
Runs RAG Workspace for other people on your own network, without a cloud service.
Guide: docs/operations/SELF-HOSTED-NETWORK.md
#>
param(
    [ValidateSet('Setup','Start','Stop','Status','AddUser','AddRole','RemoveRole','Backup','Restore')][string]$Mode = 'Status',
    [string]$Address,
    [switch]$UseHostOllama,
    [ValidateSet('On','Off')][string]$OnlineProviders,
    [string]$User,
    [ValidateSet('rag-user','rag-admin','rag-knowledge-manager','rag-content-creator','rag-workflow-designer','rag-ai-engineer','rag-auditor','rag-operator')][string]$Role = 'rag-user',
    [string]$From
)
$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '../..'))
$root = (Get-Location).Path
$envFile = Join-Path $root '.env.network'
$private = Join-Path $root 'secrets/network'
$certificate = Join-Path $root 'rag-workspace-ca.crt'
$compose = @('compose','--env-file','.env.network','-f','compose.self-hosted.yml')
$providerFile = 'compose.self-hosted.providers.yml'

function Invoke-Compose {
    & docker @compose @args
    if ($LASTEXITCODE -ne 0) { throw "Docker could not complete: $($args -join ' ')" }
}
function Write-Text([string]$Path, [string]$Text) {
    # No byte order mark: Docker, Keycloak and PostgreSQL read these files as they are.
    [IO.File]::WriteAllText($Path, $Text, (New-Object Text.UTF8Encoding($false)))
}
function New-Password([int]$Bytes = 24) {
    $data = New-Object byte[] $Bytes
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($data)
    $random.Dispose()
    return -join ($data | ForEach-Object { $_.ToString('x2') })
}
function Get-Settings {
    if (-not (Test-Path $envFile)) { throw 'Run this script with -Mode Setup first.' }
    $values = @{}
    foreach ($line in [IO.File]::ReadAllLines($envFile)) {
        if ($line -match '^([A-Z_]+)=(.*)$') { $values[$Matches[1]] = $Matches[2] }
    }
    return $values
}
function Get-NetworkAddress {
    # Asks the system which local address it would use. Nothing is sent.
    $socket = New-Object Net.Sockets.Socket([Net.Sockets.AddressFamily]::InterNetwork, [Net.Sockets.SocketType]::Dgram, [Net.Sockets.ProtocolType]::Udp)
    try { $socket.Connect('192.0.2.1', 9); return $socket.LocalEndPoint.Address.ToString() }
    catch { throw 'Could not find this computer''s network address. Pass it with -Address.' }
    finally { $socket.Dispose() }
}
function Export-Certificate {
    for ($i = 0; $i -lt 15; $i++) {
        & docker @compose exec -T gateway test -s /data/caddy/pki/authorities/local/root.crt
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 2
    }
    Invoke-Compose cp gateway:/data/caddy/pki/authorities/local/root.crt $certificate
}
function Add-ProviderFile {
    if (-not (Test-Path $envFile) -or (Get-Settings).RAG_ONLINE_PROVIDERS -ne 'On') { return }
    # Docker needs every key file to exist. An empty file means no key.
    foreach ($match in [regex]::Matches([IO.File]::ReadAllText((Join-Path $root $providerFile)), 'secrets/\w+\.txt')) {
        $path = Join-Path $root $match.Value
        if (-not (Test-Path $path)) {
            New-Item -ItemType Directory -Force -Path (Split-Path $path) | Out-Null
            Write-Text $path ''
        }
    }
    $script:compose += @('-f', $providerFile)
}
function Start-Network {
    $settings = Get-Settings
    $origin = "https://$($settings.RAG_HOST)"
    Invoke-Compose up -d --build --remove-orphans
    # Keep the sign-in addresses right when this computer's address changes.
    Invoke-Compose exec -T keycloak bash /opt/rag/keycloak-admin.sh sync-address $origin
    if ($settings.COMPOSE_PROFILES -eq 'bundled-ollama') {
        Invoke-Compose exec -T ollama ollama pull $settings.OLLAMA_CHAT_MODEL
        Invoke-Compose exec -T ollama ollama pull $settings.OLLAMA_EMBED_MODEL
    }
    Export-Certificate
    Write-Host ''
    Write-Host "RAG Workspace is running at $origin"
    Write-Host "Install rag-workspace-ca.crt on each computer that will use it."
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker is not installed or not on PATH.' }
if ($OnlineProviders) {
    if ($Mode -ne 'Start') { throw 'Use -OnlineProviders with -Mode Start.' }
    Get-Settings | Out-Null
    $lines = @([IO.File]::ReadAllLines($envFile) | Where-Object { $_ -and $_ -notmatch '^RAG_ONLINE_PROVIDERS=' })
    Write-Text $envFile ((($lines + "RAG_ONLINE_PROVIDERS=$OnlineProviders") -join "`n") + "`n")
}
Add-ProviderFile

switch ($Mode) {
    'Setup' {
        if (-not $Address) { $Address = Get-NetworkAddress }
        $Address = $Address.ToLowerInvariant()
        if ($Address.Length -gt 253 -or $Address -notmatch '^(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*$') {
            throw 'Pass a computer name or IPv4 address only, without https://, a port or a path.'
        }
        New-Item -ItemType Directory -Force -Path $private | Out-Null
        if ($env:OS -ne 'Windows_NT') { & chmod 700 $private }
        foreach ($name in @('django_secret_key','postgres_password','keycloak_admin_password')) {
            $path = Join-Path $private "$name.txt"
            if (-not (Test-Path $path)) { Write-Text $path (New-Password) }
        }
        $current = @{}
        if (Test-Path $envFile) { $current = Get-Settings }
        $chat = 'llama3.2'; if ($current.OLLAMA_CHAT_MODEL) { $chat = $current.OLLAMA_CHAT_MODEL }
        $embed = 'granite-embedding:278m'; if ($current.OLLAMA_EMBED_MODEL) { $embed = $current.OLLAMA_EMBED_MODEL }
        $profileName = 'bundled-ollama'; if ($UseHostOllama) { $profileName = '' }
        $online = 'Off'; if ($current.RAG_ONLINE_PROVIDERS) { $online = $current.RAG_ONLINE_PROVIDERS }
        Write-Text $envFile "RAG_HOST=$Address`nCOMPOSE_PROFILES=$profileName`nOLLAMA_CHAT_MODEL=$chat`nOLLAMA_EMBED_MODEL=$embed`nRAG_ONLINE_PROVIDERS=$online`n"

        # People get accounts from you. Self-registration and password emails need a mail server.
        $realm = [IO.File]::ReadAllText((Join-Path $root 'keycloak/rag-app-realm.json')) | ConvertFrom-Json
        $realm.registrationAllowed = $false
        $realm.verifyEmail = $false
        $realm.resetPasswordAllowed = $false
        $realm | Add-Member -Force NoteProperty sslRequired 'external'
        $realm | Add-Member -Force NoteProperty bruteForceProtected $true
        $client = $realm.clients | Where-Object { $_.clientId -eq 'rag-frontend' }
        $client.baseUrl = "https://$Address/"
        $client.redirectUris = @("https://$Address/*")
        $client.webOrigins = @("https://$Address")
        $client.attributes | Add-Member -Force NoteProperty 'post.logout.redirect.uris' "https://$Address/"
        Write-Text (Join-Path $private 'realm.json') ($realm | ConvertTo-Json -Depth 30)
        Invoke-Compose config --quiet
        Write-Host "Ready for https://$Address"
        Write-Host 'Next: run this script with -Mode Start.'
    }
    'Start' { Start-Network }
    'Stop' { Get-Settings | Out-Null; Invoke-Compose stop; Write-Host 'Stopped. All data is kept.' }
    'Status' { Get-Settings | Out-Null; Invoke-Compose ps -a }
    'AddUser' {
        $settings = Get-Settings
        if ($User -notmatch '^[A-Za-z0-9][A-Za-z0-9._@-]{1,63}$') { throw 'Pass -User with 2 to 64 letters, numbers, dots, dashes, underscores or @.' }
        $password = New-Password 8
        $password | & docker @compose exec -T keycloak bash /opt/rag/keycloak-admin.sh add-user $User $Role
        if ($LASTEXITCODE -ne 0) { throw 'The account was not fully created. Check the message above and the Keycloak admin page.' }
        Write-Host "Created $User. Temporary password: $password"
        Write-Host "They choose their own password the first time they sign in at https://$($settings.RAG_HOST)"
    }
    { $_ -in 'AddRole','RemoveRole' } {
        Get-Settings | Out-Null
        if ($User -notmatch '^[A-Za-z0-9][A-Za-z0-9._@-]{1,63}$') { throw 'Pass -User with an existing user name.' }
        $action = @{ AddRole = 'add-role'; RemoveRole = 'remove-role' }[$Mode]
        Invoke-Compose exec -T keycloak bash /opt/rag/keycloak-admin.sh $action $User $Role
        if ($Mode -eq 'RemoveRole') {
            $id = ((& docker @compose exec -T keycloak bash /opt/rag/keycloak-admin.sh id $User) -join '').Trim()
            if ($id -notmatch '^[0-9a-f-]{36}$') { throw 'The role was removed, but the current sign-in could not be ended. It ends by itself within five minutes.' }
            Invoke-Compose exec -T backend python manage.py access --revoke $id
        }
        Write-Host "Done. $User needs to sign in again."
    }
    'Backup' {
        Get-Settings | Out-Null
        $target = Join-Path $root ('network-backups/' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
        New-Item -ItemType Directory -Force -Path $target | Out-Null
        Write-Host 'Pausing the workspace so the files and database match.'
        Invoke-Compose stop gateway backend celery-worker keycloak
        try {
            foreach ($database in @('ragdb','keycloak')) {
                Invoke-Compose exec -T db pg_dump -U raguser -Fc -f "/tmp/$database.dump" $database
                Invoke-Compose cp "db:/tmp/$database.dump" (Join-Path $target "$database.dump")
                Invoke-Compose exec -T db rm "/tmp/$database.dump"
            }
            Invoke-Compose run --rm --no-deps -T -v "${target}:/backup" backend tar -czf /backup/media.tar.gz -C /var/lib/rag/media .
            Invoke-Compose run --rm --no-deps -T -v "${target}:/backup" gateway tar -czf /backup/certificates.tar.gz -C /data .
            Copy-Item (Join-Path $private 'keycloak_admin_password.txt') $target
            Write-Text (Join-Path $target 'complete.txt') "RAG Workspace network backup`n"
        }
        finally { Invoke-Compose start keycloak backend celery-worker gateway }
        Write-Host "Backup saved in $target"
        Write-Host 'It holds private documents and an admin password. Keep a copy on another disk.'
    }
    'Restore' {
        Get-Settings | Out-Null
        if (-not $From) { throw 'Pass the backup folder with -From.' }
        $source = (Resolve-Path $From).Path
        foreach ($name in @('complete.txt','ragdb.dump','keycloak.dump','media.tar.gz','certificates.tar.gz','keycloak_admin_password.txt')) {
            if (-not (Test-Path (Join-Path $source $name))) { throw "This backup is incomplete: $name is missing." }
        }
        Write-Host "This replaces every account, document and conversation in the network workspace with $source"
        if ((Read-Host 'Type RESTORE to continue') -cne 'RESTORE') { throw 'Nothing was changed.' }
        Invoke-Compose build backend gateway
        Invoke-Compose up -d --wait db
        # Check every file before removing anything.
        foreach ($database in @('ragdb','keycloak')) {
            Invoke-Compose cp (Join-Path $source "$database.dump") "db:/tmp/$database.dump"
            Invoke-Compose exec -T db pg_restore -f /dev/null "/tmp/$database.dump"
        }
        foreach ($name in @('media','certificates')) { Invoke-Compose run --rm --no-deps -T -v "${source}:/backup:ro" backend tar -tzf "/backup/$name.tar.gz" | Out-Null }
        Invoke-Compose stop gateway backend celery-worker keycloak
        foreach ($database in @('ragdb','keycloak')) {
            Invoke-Compose exec -T db dropdb -U raguser --if-exists --force $database
            Invoke-Compose exec -T db createdb -U raguser $database
            Invoke-Compose exec -T db pg_restore -U raguser --no-owner --exit-on-error -d $database "/tmp/$database.dump"
            Invoke-Compose exec -T -u root db rm "/tmp/$database.dump"
        }
        Invoke-Compose run --rm --no-deps -T -v "${source}:/backup:ro" backend sh -c 'find /var/lib/rag/media -mindepth 1 -delete && tar -xzf /backup/media.tar.gz -C /var/lib/rag/media'
        Invoke-Compose run --rm --no-deps -T -v "${source}:/backup:ro" gateway sh -c 'find /data -mindepth 1 -delete && tar -xzf /backup/certificates.tar.gz -C /data'
        Copy-Item -Force (Join-Path $source 'keycloak_admin_password.txt') $private
        Start-Network
    }
}
