# Recovery Utilities

## Purpose

Provide portable environment readiness checks and
recovery guidance for the RAG Agentic AI Platform.

The recovery utilities support different Windows
development laptops without requiring a specific
drive letter.

## Environment Readiness

Run the following command from the repository root:

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\recovery\check-environment.ps1"

## Automated Checks

The environment readiness script checks:

- Git availability
- Docker availability
- Ollama availability
- WSL availability
- 7-Zip Manager availability
- Environment configuration file presence
- Docker Compose configuration file presence
- Docker secret file presence
- Private media directory presence
- Private files excluded from Git tracking
- Docker Compose configuration validity
- Docker daemon connectivity
- Required Ollama models

## Required Ollama Models

- llama3.2
- qwen2.5:3b
- granite-embedding:278m (or the model set in `OLLAMA_EMBED_MODEL`)

## Exit Codes

| Code | Meaning |
|---|---|
| 0 | All implemented checks passed |
| 1 | One or more checks failed |

## Backup Verification

Use 7-Zip Manager for:

- Encrypted archive creation
- Password verification
- Archive integrity testing
- Backup content inspection
- Backup extraction

A successful archive test should report:

    There are no errors

PowerShell checksum verification is optional
for additional copy-integrity checks.

## Security Requirements

The environment script does not display
credential values.

Never commit:

- Actual .env files
- API secret files
- Private runtime media
- PostgreSQL database dumps
- Langflow persistent backups
- Encrypted recovery archives

Store recovery archives outside the repository.

## Non-Destructive Operation

The environment readiness script does not:

- Delete local files
- Restore databases
- Restart Docker containers
- Modify Docker volumes
- Change application configuration
- Modify Git history
- Repair external storage devices
- Execute paid AI provider requests

## Recovery Documentation

See the following documents:

- docs/BACKUP-RECOVERY.md
- docs/CROSS-LAPTOP-RECOVERY.md

Use the PostgreSQL and Langflow recovery manifests
and their corresponding scripts for actual restoration.

Always restore into an isolated environment first.

## Limitations

Environment readiness does not guarantee:

- Valid API credentials
- Correct restored database contents
- Successful Keycloak authentication
- Successful Langflow workflow execution
- Correct vector retrieval results
- Successful cross-laptop restoration
- Full operational application recovery

Archive integrity testing does not replace
operational recovery testing.

## Development Branch

phase10-10-backup-recovery

## Recovery Tooling

- GitHub: source code and documentation
- PowerShell: environment checks and Git operations
- Docker: application infrastructure
- PostgreSQL: relational and vector data
- 7-Zip Manager: encrypted backup management
- Ollama: local language and embedding models
