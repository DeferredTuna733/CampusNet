param(
    [ValidateSet('enable', 'disable')][string]$Mode,
    [string]$Python,
    [string]$Script,
    [string]$AppExe,
    [switch]$ValidateOnly,
    [string]$Wifi = 'SZCU-331',
    [ValidateRange(5,60)][int]$WaitSeconds = 15
)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1') -Force
Import-Module (Join-Path $PSHOME 'Modules\ScheduledTasks\ScheduledTasks.psd1') -Force
$startupDirectory = [Environment]::GetFolderPath('Startup')
$shortcutPath = Join-Path $startupDirectory 'SZCUCampusNet.lnk'
$runRegistryPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$taskName = 'SZCUCampusNet'
if ($Mode -eq 'disable') {
    $existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($existingTask) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false }
    if (Test-Path -LiteralPath $shortcutPath) { Remove-Item -LiteralPath $shortcutPath }
    if (Test-Path -LiteralPath $runRegistryPath) {
        Remove-ItemProperty -LiteralPath $runRegistryPath -Name 'SZCUCampusNet' -ErrorAction SilentlyContinue
    }
    exit 0
}
if (!$AppExe -and (!(Test-Path -LiteralPath $Python) -or !(Test-Path -LiteralPath $Script))) {
    throw 'Python or login script missing.'
}
$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent().Name
if (!$AppExe) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'build_portal_guard.ps1')
    if ($LASTEXITCODE -ne 0) { throw 'Building the windowless popup guard failed.' }
} elseif (!(Test-Path -LiteralPath $AppExe) -or !(Test-Path -LiteralPath (Join-Path $PSScriptRoot 'bin\portal_guard.exe'))) {
    throw 'Packaged application or guard missing.'
}
if (!$ValidateOnly) {
    & netsh.exe wlan set profileparameter "name=$Wifi" connectionmode=auto | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Cannot enable automatic campus Wi-Fi connection.' }
}
$projectDirectory = if ($AppExe) { Split-Path -Parent $AppExe } else { Split-Path -Parent $Script }
# Use the GUI-subsystem interpreter directly, avoiding both shell consoles
# and the virtual environment's extra redirector process.
if (!$AppExe) {
$venvConfig = Join-Path $projectDirectory '.venv\pyvenv.cfg'
$homeLine = Get-Content -LiteralPath $venvConfig | Where-Object { $_ -match '^home\s*=' } | Select-Object -First 1
if (!$homeLine) { throw 'Python installation path missing.' }
$Python = Join-Path (($homeLine -split '=', 2)[1].Trim()) 'pythonw.exe'
if (!(Test-Path -LiteralPath $Python)) { throw 'Windowless Python missing.' }
$action = New-ScheduledTaskAction -Execute $Python -Argument ('"' + $Script + '"') -WorkingDirectory $projectDirectory
} else {
    $Python = $AppExe
    $action = New-ScheduledTaskAction -Execute $AppExe -Argument '--worker' -WorkingDirectory $projectDirectory
}
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $currentUser
$principal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds ($WaitSeconds + 25))
if ($ValidateOnly) {
    @{ Execute=$action.Execute; Arguments=$action.Arguments; ExecutionTimeLimit=$settings.ExecutionTimeLimit } | ConvertTo-Json -Compress
    exit 0
}
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'One silent campus login at user sign-in' -Force | Out-Null
$shell = New-Object -ComObject WScript.Shell
foreach ($entry in @(@{ Name='立即联网'; Arguments='' }, @{ Name='关闭自启动'; Arguments=' --disable-startup' }, @{ Name='配置校园网'; Arguments='' })) {
    $link = $shell.CreateShortcut((Join-Path $projectDirectory ($entry.Name + '.lnk')))
    $link.TargetPath = $Python
    $link.Arguments = '"' + $Script + '"' + $entry.Arguments
    if ($entry.Name -eq '配置校园网') {
        $link.Arguments = '"' + (Join-Path $projectDirectory 'config_ui.pyw') + '"'
    }
    if ($AppExe) {
        $link.Arguments = '--worker' + $entry.Arguments
        if ($entry.Name -eq '配置校园网') { $link.Arguments = '' }
    }
    $link.WorkingDirectory = $projectDirectory
    $link.Save()
}
# Remove only this program's older launch entries after task registration succeeds.
if (Test-Path -LiteralPath $runRegistryPath) {
    Remove-ItemProperty -LiteralPath $runRegistryPath -Name 'SZCUCampusNet' -ErrorAction SilentlyContinue
}
if (Test-Path -LiteralPath $shortcutPath) { Remove-Item -LiteralPath $shortcutPath }
