
# This helper configures only the password-free SQLite fallback.
# It never prompts for or handles a database password.
#   .\scripts\set_database_url.ps1
$ErrorActionPreference = 'Stop'
$EnvPath = Join-Path (Split-Path -Parent $PSScriptRoot) '.env'
$ExistingLines = @()
if (Test-Path -LiteralPath $EnvPath) {
    $ExistingLines = @(Get-Content -LiteralPath $EnvPath)
}
$KeptLines = @($ExistingLines | Where-Object { $_ -notmatch '^\s*(?:export\s+)?DATABASE_URL\s*=' })
$KeptLines += 'DATABASE_URL=sqlite:///./hr_demo.db'
Set-Content -LiteralPath $EnvPath -Value $KeptLines -Encoding utf8
Write-Output 'Wrote exactly one password-free DATABASE_URL line to backend/.env.'
Write-Output 'DATABASE_URL (masked): sqlite:///./hr_demo.db'
