<#
.SYNOPSIS
  Backup the local E Jia Qian Wen deployment: MySQL dump + MinIO objects.

.DESCRIPTION
  Creates a timestamped folder under -OutputDir, dumps the ejqw database,
  mirrors the MinIO bucket, and prunes old backup folders.

.EXAMPLE
  .\scripts\backup.ps1

.EXAMPLE
  .\scripts\backup.ps1 -OutputDir D:\backups\ejqw -Keep 14
#>
param(
    [string]$OutputDir = (Join-Path $PSScriptRoot "..\backups"),
    [int]$Keep = 7
)

$ErrorActionPreference = "Stop"

$composeDir = (Resolve-Path (Join-Path $PSScriptRoot "..\backend\deploy")).Path
$envFile = Join-Path $composeDir ".env"
if (-not (Test-Path $envFile)) {
    throw "env file not found: $envFile"
}

$envMap = @{}
Get-Content $envFile | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z0-9_]+)\s*=\s*(.*?)\s*$') {
        $envMap[$matches[1]] = $matches[2]
    }
}
$rootPwd = $envMap['MYSQL_ROOT_PASSWORD']
if (-not $rootPwd) {
    throw "MYSQL_ROOT_PASSWORD is missing in $envFile"
}

if (-not (Test-Path $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
}
$OutputDir = (Resolve-Path $OutputDir).Path
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$dest = Join-Path $OutputDir $stamp
New-Item -ItemType Directory -Path $dest -Force | Out-Null

Push-Location $composeDir
try {
    Write-Host "[1/2] dumping MySQL ..."
    docker compose exec -T mysql sh -c "mysqldump -uroot -p$rootPwd --single-transaction --routines --databases ejqw > /tmp/ejqw.sql"
    if ($LASTEXITCODE -ne 0) { throw "mysqldump failed" }
    docker cp ejqw-mysql-1:/tmp/ejqw.sql (Join-Path $dest "ejqw.sql") | Out-Null

    Write-Host "[2/2] mirroring MinIO bucket ..."
    docker compose exec -T minio sh -c 'mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && rm -rf /tmp/minio-backup && mc mirror --overwrite local/ejqw /tmp/minio-backup >/dev/null'
    if ($LASTEXITCODE -ne 0) { throw "mc mirror failed" }
    docker cp ejqw-minio-1:/tmp/minio-backup (Join-Path $dest "minio") | Out-Null
} finally {
    Pop-Location
}

$files = Get-ChildItem $dest -Recurse -File
$totalMb = [math]::Round(($files | Measure-Object Length -Sum).Sum / 1MB, 2)
Write-Host "backup done: $dest"
Write-Host "files: $($files.Count), size: ${totalMb} MB"

$dirs = Get-ChildItem $OutputDir -Directory | Sort-Object Name -Descending
if ($dirs.Count -gt $Keep) {
    $dirs | Select-Object -Skip $Keep | ForEach-Object {
        Remove-Item $_.FullName -Recurse -Force
        Write-Host "pruned: $($_.Name)"
    }
}
