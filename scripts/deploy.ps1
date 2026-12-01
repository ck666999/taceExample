# 一键部署（Docker Compose）：构建镜像、启动全部服务并等待 API 健康
# 用法：
#   .\scripts\deploy.ps1
#   .\scripts\deploy.ps1 -NoBuild        # 复用已有镜像
param(
    [switch]$NoBuild
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location "$root\backend\deploy"

# 从 .env 读取端口，便于本地覆盖
function Get-EnvPort([string]$key, [int]$default) {
    $file = Join-Path (Get-Location) ".env"
    if (-not (Test-Path $file)) { return $default }
    $line = Get-Content $file | Where-Object { $_ -match "^$key=" } | Select-Object -First 1
    if (-not $line) { return $default }
    return [int](($line -split "=", 2)[1])
}

$appPort = Get-EnvPort "APP_PORT" 8000
$webPort = Get-EnvPort "WEB_PORT" 8080
$teacherPort = Get-EnvPort "WEB_TEACHER_PORT" 8082
$studentPort = Get-EnvPort "WEB_STUDENT_PORT" 8083

if ($NoBuild) {
    docker compose up -d
} else {
    docker compose up -d --build
}
if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }

$health = $null
for ($i = 0; $i -lt 60; $i++) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$appPort/health" -TimeoutSec 5
        if ($health.status -eq "ok") { break }
    } catch {
        # 启动中，继续等待
    }
    Start-Sleep -Seconds 3
}
Pop-Location

if ($null -eq $health -or $health.status -ne "ok") {
    Write-Error "API 健康检查失败（http://127.0.0.1:$appPort/health），请查看 docker compose logs app"
    exit 1
}

Write-Host "部署完成：" -ForegroundColor Green
Write-Host "  教师端  http://localhost:$webPort/teacher/"
Write-Host "  学生端  http://localhost:$webPort/student/"
Write-Host "  旧地址  http://localhost:$teacherPort（301）、http://localhost:$studentPort（301）"
Write-Host "  API     http://localhost:$appPort"
