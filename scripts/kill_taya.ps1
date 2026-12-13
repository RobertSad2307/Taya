# Останавливает все процессы python, запускающие app.main (Таю).
# Использование: .\scripts\kill_taya.ps1
# Или двойной клик — если проводник запускает PowerShell от имени администратора.

$ErrorActionPreference = "SilentlyContinue"

$procs = Get-CimInstance Win32_Process | Where-Object {
    $_.CommandLine -like "*app.main*" -and $_.Name -like "python*"
}

if (-not $procs) {
    Write-Host "Тая не запущена — processes не найдены." -ForegroundColor Green
    exit 0
}

$count = 0
foreach ($p in $procs) {
    try {
        Stop-Process -Id $p.ProcessId -Force
        Write-Host "Убит процесс PID $($p.ProcessId)" -ForegroundColor Yellow
        $count++
    } catch {
        Write-Host "Не удалось убить PID $($p.ProcessId): $_" -ForegroundColor Red
    }
}

if ($count -gt 0) {
    Write-Host "Остановлено процессов: $count" -ForegroundColor Green
} else {
    Write-Host "Ничего не остановлено." -ForegroundColor Yellow
}