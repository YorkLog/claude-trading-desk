#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Reset PG postgres password via temporary trust mode in pg_hba.conf.

.DESCRIPTION
  Used when PG installer password and keyring pg_password have drifted
  apart. This script atomically:
    1. Stops PG service
    2. Backs up pg_hba.conf
    3. Writes trust-only pg_hba.conf (localhost only)
    4. Starts PG service (no password required)
    5. Prompts user for NEW password (SecureString, no echo)
    6. Runs ALTER USER postgres WITH PASSWORD ...
    7. Restores original pg_hba.conf (scram-sha-256) and restarts service

  finally block guarantees pg_hba.conf is restored even on failure.

.EXECUTION
  Admin PowerShell:
    powershell -ExecutionPolicy Bypass -File C:\trading-desk\scripts\reset_pg_via_trust.ps1

.NOTES
  Requires PG 16 installed with:
    data_dir  = C:\trading-desk\data\postgres
    service   = postgresql-x64-16
    psql.exe  = C:\Program Files\PostgreSQL\16\bin\psql.exe

  All script output in English (ASCII only) to avoid PS 5.1 GBK encoding
  issues with .ps1 files.
#>

$ErrorActionPreference = 'Stop'

$dataDir  = "C:\trading-desk\data\postgres"
$hbaPath  = Join-Path $dataDir "pg_hba.conf"
$psqlPath = "C:\Program Files\PostgreSQL\16\bin\psql.exe"
$service  = "postgresql-x64-16"

Write-Host "=== Reset PG postgres password (trust mode) ===" -ForegroundColor Cyan

# Preflight
if (-not (Test-Path $hbaPath)) {
    Write-Host "[X] pg_hba.conf not found: $hbaPath" -ForegroundColor Red
    exit 1
}
if (-not (Test-Path $psqlPath)) {
    Write-Host "[X] psql not found: $psqlPath" -ForegroundColor Red
    exit 1
}
try {
    Get-Service $service | Out-Null
} catch {
    Write-Host "[X] Service $service not found" -ForegroundColor Red
    exit 1
}

# Backup pg_hba.conf
$backup = "$hbaPath.bak_$(Get-Date -Format 'yyyyMMdd_HHmmss')"
Copy-Item $hbaPath $backup
Write-Host "[OK] pg_hba.conf backed up to: $backup" -ForegroundColor Green

$hbaReplaced = $false
$script:resetSucceeded = $false

try {
    # 1. Stop service
    Write-Host ""
    Write-Host "[1/6] Stopping PG service..." -ForegroundColor Cyan
    Stop-Service $service
    Start-Sleep -Seconds 2

    # 2. Write trust-mode pg_hba.conf
    Write-Host "[2/6] Writing trust-mode pg_hba.conf (127.0.0.1 + ::1 only)..." -ForegroundColor Cyan
    $trustHba = @"
# TEMPORARY trust mode for password reset (auto-restored)
host    all             all             127.0.0.1/32            trust
host    all             all             ::1/128                 trust
"@
    $trustHba | Out-File -FilePath $hbaPath -Encoding ASCII -Force
    $hbaReplaced = $true

    # 3. Start service (trust)
    Write-Host "[3/6] Starting PG service (trust mode)..." -ForegroundColor Cyan
    Start-Service $service
    Start-Sleep -Seconds 3

    # 4. Prompt new password (no echo)
    Write-Host ""
    Write-Host "[4/6] Enter NEW postgres password (no echo):" -ForegroundColor Yellow
    Write-Host "      Recommended: 8-10 chars, lowercase + digits, no quotes or backslash" -ForegroundColor Yellow
    $secure = Read-Host "New password" -AsSecureString
    $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        $newPw = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
    } finally {
        [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }

    if ([string]::IsNullOrEmpty($newPw)) {
        throw "New password is empty"
    }
    if ($newPw.Contains("'") -or $newPw.Contains("\")) {
        throw "New password contains forbidden chars (single quote or backslash)"
    }
    if ($newPw.Length -lt 6 -or $newPw.Length -gt 64) {
        throw "New password length must be 6-64 (current = $($newPw.Length))"
    }

    # 5. ALTER USER via psql
    Write-Host "[5/6] Running ALTER USER postgres WITH PASSWORD ..." -ForegroundColor Cyan
    $escaped = $newPw.Replace("'", "''")
    $sql = "ALTER USER postgres WITH PASSWORD '$escaped'"
    & $psqlPath -U postgres -d postgres -h 127.0.0.1 -c $sql
    if ($LASTEXITCODE -ne 0) {
        throw "psql ALTER USER failed (exit=$LASTEXITCODE)"
    }

    Write-Host "[OK] PG postgres password has been reset" -ForegroundColor Green
    $script:resetSucceeded = $true
}
catch {
    Write-Host ""
    Write-Host "[X] Failure: $_" -ForegroundColor Red
}
finally {
    Write-Host ""
    Write-Host "[6/6] Restoring pg_hba.conf + restarting service..." -ForegroundColor Cyan
    if ($hbaReplaced) {
        Stop-Service $service -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
        Copy-Item $backup $hbaPath -Force
        Start-Service $service
        Start-Sleep -Seconds 3
        Write-Host "[OK] pg_hba.conf restored to scram-sha-256 + service restarted" -ForegroundColor Green
    } else {
        Write-Host "[OK] pg_hba.conf not changed, nothing to restore" -ForegroundColor Green
    }

    if (Test-Path variable:newPw) {
        $newPw = $null
    }
    [System.GC]::Collect()
}

if ($script:resetSucceeded) {
    Write-Host ""
    Write-Host "=== NEXT STEP ===" -ForegroundColor Green
    Write-Host "Back to Git Bash and run:" -ForegroundColor Green
    Write-Host "  cd /d/china-invest" -ForegroundColor Green
    Write-Host "  uv run python scripts/setup_secrets.py --rewrite --key pg_password" -ForegroundColor Green
    Write-Host "Enter the SAME new password (twice), done." -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "[!] Reset did not succeed. Check $backup vs $hbaPath" -ForegroundColor Red
    exit 1
}
