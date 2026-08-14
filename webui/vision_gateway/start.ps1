# 考工 · 视觉识别网关一键启动（PowerShell）
# 用法:  powershell -ExecutionPolicy Bypass -File webui/vision_gateway/start.ps1
# 说明:  默认同时启动 ①视觉网关 :8787  ②静态 WebUI :8080；Ctrl+C 停止两者。
#        自定义令牌:  $env:KAOGONG_VISION_TOKEN="your-token"; 然后运行本脚本。
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")

Write-Host "[start] 视觉网关 http://127.0.0.1:8787  (token: $($env:KAOGONG_VISION_TOKEN ?? 'kaogong-demo-token'))"
$gateway = Start-Process python -ArgumentList @(
    (Join-Path $PSScriptRoot "app.py"), "--host", "127.0.0.1", "--port", "8787"
) -WorkingDirectory $root -PassThru -WindowStyle Hidden

Write-Host "[start] 静态 WebUI http://127.0.0.1:8080/"
$web = Start-Process python -ArgumentList @("-m", "http.server", "8080", "--directory", (Join-Path $root "webui")) -WorkingDirectory $root -PassThru -WindowStyle Hidden

Write-Host "[start] 已启动。浏览器打开 http://127.0.0.1:8080/  → 导航「图片识别」"
Write-Host "[start] 按 Ctrl+C 退出（将同时结束网关与静态服务器）"
try {
  Wait-Process -Id $gateway.Id -Timeout 999999 -ErrorAction SilentlyContinue
} catch {}
try { Stop-Process -Id $web.Id -Force -ErrorAction SilentlyContinue } catch {}
try { Stop-Process -Id $gateway.Id -Force -ErrorAction SilentlyContinue } catch {}
Write-Host "[start] 已停止。"
