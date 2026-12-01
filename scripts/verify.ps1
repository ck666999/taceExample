# 发布前校验：后端测试 + 迁移一致性 + 双端构建
# 用法：
#   .\scripts\verify.ps1
#   .\scripts\verify.ps1 -DatabaseUrl "mysql+aiomysql://ejqw:ejqw@127.0.0.1:3310/ejqw"
param(
    [string]$DatabaseUrl = "",
    [switch]$SkipWeb
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

if ($DatabaseUrl) {
    $env:EJQW_DATABASE_URL = $DatabaseUrl
}
if (-not $env:EJQW_DATABASE_URL) {
    $env:EJQW_DATABASE_URL = "mysql+aiomysql://ejqw:ejqw@127.0.0.1:3310/ejqw"
}

Write-Host "== 后端测试 ==" -ForegroundColor Cyan
Push-Location "$root\backend"
python -m pytest -q
if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }

Write-Host "== 迁移一致性 ==" -ForegroundColor Cyan
python -m alembic check
if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
python -m alembic current
Pop-Location

if (-not $SkipWeb) {
    Write-Host "== 教师端构建 ==" -ForegroundColor Cyan
    Push-Location "$root\web"
    pnpm --filter @ejqw/teacher build
    if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }

    Write-Host "== 学生端构建 ==" -ForegroundColor Cyan
    pnpm --filter @ejqw/student build
    if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
    Pop-Location
}

Write-Host "verify ok" -ForegroundColor Green
