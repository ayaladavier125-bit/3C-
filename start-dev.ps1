# 一键启动前后端开发服务（FastAPI :8000 + Vue 3 Vite :5173）
$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$BackendDir = Join-Path $Root "backend-fastapi"
$FrontendDir = Join-Path $Root "frontend-vue"
$UvicornExe = Join-Path $BackendDir ".venv\Scripts\uvicorn.exe"

if (-not (Test-Path $UvicornExe)) {
    Write-Host "[错误] 未找到后端虚拟环境: $UvicornExe" -ForegroundColor Red
    Read-Host "按回车键退出"
    exit 1
}

function Test-PortListening([int]$Port) {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return [bool]$conn
}

# 1) 启动后端 FastAPI (:8000)
if (Test-PortListening 8000) {
    Write-Host "[跳过] 端口 8000 已在监听（后端可能已启动）" -ForegroundColor Yellow
} else {
    Write-Host "[1/2] 正在启动 FastAPI 后端 (http://127.0.0.1:8000)..." -ForegroundColor Cyan
    $BackendCmd = "Set-Location '$BackendDir'; `$Host.UI.RawUI.WindowTitle = 'Amazon 3C DSS - Backend :8000'; .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000"
    Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $BackendCmd
}

# 2) 启动前端 Vue 3 Vite (:5173)
if (Test-PortListening 5173) {
    Write-Host "[跳过] 端口 5173 已在监听（前端可能已启动）" -ForegroundColor Yellow
} else {
    Write-Host "[2/2] 正在启动 Vue 3 前端 (http://localhost:5173)..." -ForegroundColor Cyan
    $FrontendCmd = "Set-Location '$FrontendDir'; `$Host.UI.RawUI.WindowTitle = 'Amazon 3C DSS - Frontend :5173'; npm run dev"
    Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $FrontendCmd
}

# 等待服务就绪后自动打开浏览器
Write-Host "等待服务就绪中..." -ForegroundColor DarkGray
for ($i = 0; $i -lt 15; $i++) {
    Start-Sleep -Seconds 1
    if ((Test-PortListening 8000) -and (Test-PortListening 5173)) {
        break
    }
}

Write-Host ""
Write-Host "启动完成！" -ForegroundColor Green
Write-Host "  前端驾驶舱: http://localhost:5173"
Write-Host "  后端 API 文档: http://127.0.0.1:8000/docs"
Write-Host "  关闭对应终端窗口即可停止服务。" -ForegroundColor DarkGray

Start-Process "http://localhost:5173"
