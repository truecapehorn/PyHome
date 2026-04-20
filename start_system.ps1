# ===========================
# PyHome - System Start Script
# ===========================

$BASE_DIR = Split-Path -Parent $MyInvocation.MyCommand.Path
$VENV_DIR = "$BASE_DIR\.venv"
$VENV_PY = "$VENV_DIR\Scripts\python.exe"

Write-Host "--- Uruchamianie Systemu PyHome ---" -ForegroundColor Cyan

function Find-WindowsPython {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $pyPath = (py -3 -c "import sys; print(sys.executable)" 2>$null)
        if ($pyPath -and (Test-Path $pyPath) -and $pyPath -notmatch '/usr/') {
            return $pyPath
        }
    }

    foreach ($cmd in @('python3', 'python')) {
        $found = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($found -and $found.Source -notmatch 'WindowsApps' -and $found.Source -match '\\') {
            $testPath = (& $cmd -c "import sys; print(sys.executable)" 2>$null)
            if ($testPath -and $testPath -notmatch '/usr/') {
                return $testPath
            }
        }
    }
    return $null
}

function Test-VenvValid {
    if (-not (Test-Path $VENV_PY)) { return $false }
    $cfg = "$VENV_DIR\pyvenv.cfg"
    if (Test-Path $cfg) {
        $venvHome = (Get-Content $cfg | Where-Object { $_ -match '^home\s*=' }) -replace '^home\s*=\s*', ''
        if ($venvHome -match '^/') {
            Write-Host "[WARN] Venv wskazuje na linuxowy Python ($venvHome) - przebudowuje." -ForegroundColor Yellow
            return $false
        }
    }
    return $true
}

if (-not (Test-VenvValid)) {
    if (Test-Path $VENV_DIR) {
        Write-Host "[INFO] Usuwam nieprawidlowe srodowisko..." -ForegroundColor Yellow
        Remove-Item -Recurse -Force $VENV_DIR
    }

    $SYS_PYTHON = Find-WindowsPython
    if (-not $SYS_PYTHON) {
        Write-Host "[ERROR] Nie znaleziono windowsowego Pythona 3." -ForegroundColor Red
        exit 1
    }

    Write-Host "[INFO] Tworze srodowisko wirtualne przez: $SYS_PYTHON" -ForegroundColor Yellow
    & $SYS_PYTHON -m venv $VENV_DIR
    if (-not (Test-Path $VENV_PY)) {
        Write-Host "[ERROR] Nie udało sie utworzyc .venv" -ForegroundColor Red
        exit 1
    }
}

Write-Host "[INFO] Aktualizuje pip i instaluje zaleznosci..." -ForegroundColor Yellow
& $VENV_PY -m ensurepip --upgrade 2>$null
& $VENV_PY -m pip install --upgrade pip -q
& $VENV_PY -m pip install -r "$BASE_DIR\server\requirements.txt" -q
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] Instalacja zaleznosci nie powiodła sie." -ForegroundColor Red
    exit 1
}
Write-Host "[OK] Zaleznosci gotowe." -ForegroundColor Green

foreach ($port in @(5000, 5001)) {
    $pid_ = (netstat -ano | Select-String ":$port\s" | Select-String "LISTENING" | ForEach-Object { ($_ -split '\s+')[-1] } | Select-Object -First 1)
    if ($pid_) {
        Stop-Process -Id $pid_ -Force -ErrorAction SilentlyContinue
        Write-Host "[INFO] Zatrzymano proces na porcie $port (PID $pid_)" -ForegroundColor Yellow
    }
}

Write-Host "[INFO] Startuje PyHome Server na porcie 5000..." -ForegroundColor Yellow
$serverProcess = Start-Process powershell `
    -ArgumentList "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle = 'PyHome SERVER'; & '$VENV_PY' server/run.py" `
    -WorkingDirectory $BASE_DIR `
    -PassThru
Write-Host "[OK] Server uruchomiony (PID $($serverProcess.Id))" -ForegroundColor Green

Write-Host "[INFO] Czekam na gotowosc servera (127.0.0.1:5000)..." -ForegroundColor Yellow
$timeout = 60
$elapsed = 0
$ready = $false
while ($elapsed -lt $timeout) {
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $tcp.Connect('127.0.0.1', 5000)
        $tcp.Close()
        $ready = $true
        break
    }
    catch {
        Start-Sleep -Seconds 1
        $elapsed++
    }
}

if (-not $ready) {
    Write-Host "[ERROR] Server nie uruchomił sie w ciagu ${timeout}s. Sprawdz okno 'PyHome SERVER'." -ForegroundColor Red
    exit 1
}
Write-Host "[OK] Server gotowy." -ForegroundColor Green

Write-Host "[INFO] Startuje PyHome Client na porcie 5001..." -ForegroundColor Yellow
$clientProcess = Start-Process powershell `
    -ArgumentList "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle = 'PyHome CLIENT'; & '$VENV_PY' client/run.py" `
    -WorkingDirectory $BASE_DIR `
    -PassThru
Write-Host "[OK] Client uruchomiony (PID $($clientProcess.Id))" -ForegroundColor Green

Write-Host ""
Write-Host "-------------------------------------" -ForegroundColor Cyan
Write-Host "System uruchomiony!" -ForegroundColor Green
Write-Host "Server: http://127.0.0.1:5000" -ForegroundColor White
Write-Host "Client: http://127.0.0.1:5001" -ForegroundColor White
Write-Host "Aby zatrzymac wszystko: Ctrl+C lub zamknij terminal" -ForegroundColor Gray
Write-Host "-------------------------------------" -ForegroundColor Cyan

try {
    Wait-Process -Id $serverProcess.Id, $clientProcess.Id
}
finally {
    Write-Host "`n[INFO] Zamykanie procesow..." -ForegroundColor Yellow
    Stop-Process -Id $serverProcess.Id -Force -ErrorAction SilentlyContinue
    Stop-Process -Id $clientProcess.Id -Force -ErrorAction SilentlyContinue
    Write-Host "[OK] Procesy zatrzymane." -ForegroundColor Green
}
