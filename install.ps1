$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (!$pythonPath) { throw 'Please install Python 3.10 or later, then run this installer again.' }
if (!(Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    & $pythonPath -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Creating Python virtual environment failed.' }
}
& '.\.venv\Scripts\python.exe' -m pip --isolated install --index-url https://pypi.org/simple -r requirements.txt --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Connect to the Internet and retry.' }
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'build_portal_guard.ps1')
if ($LASTEXITCODE -ne 0) { throw 'Building the windowless popup guard failed.' }
$accountPath = Join-Path $env:LOCALAPPDATA 'SZCUCampusNet\account.json'
if (Test-Path -LiteralPath $accountPath) {
    & '.\.venv\Scripts\python.exe' campus_net.py --enable-startup
    if ($LASTEXITCODE -ne 0) { throw 'Enabling startup failed. See campus.log.' }
} else {
    $uiPython = Join-Path ((Get-Content '.venv\pyvenv.cfg' | Where-Object { $_ -match '^home\s*=' } | Select-Object -First 1) -split '=', 2)[1].Trim() 'pythonw.exe'
    $uiLink = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $PSScriptRoot '配置校园网.lnk'))
    $uiLink.TargetPath = $uiPython
    $uiLink.Arguments = '"' + (Join-Path $PSScriptRoot 'config_ui.pyw') + '"'
    $uiLink.WorkingDirectory = $PSScriptRoot
    $uiLink.Save()
    Start-Process -FilePath $uiPython -ArgumentList $uiLink.Arguments -WindowStyle Hidden
    Write-Host 'Use the configuration window to save your account and enable startup.'
    exit 0
}
Write-Host 'Installed. Silent startup enabled.'
