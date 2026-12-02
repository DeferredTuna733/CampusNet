# Optional system setting; not invoked by the login program or installer.
# Disabling NCSI can affect Windows/app Internet status detection.
param([ValidateSet('Disable', 'Restore')][string]$Mode)
$ErrorActionPreference = 'Stop'
if (!$Mode) { throw 'Specify -Mode Disable or -Mode Restore.' }
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'This optional Windows setting requires an administrator shell.'
}
$backupPath = Join-Path $PSScriptRoot 'logs\windows-network-detection-backup.json'
$settings = @(
    @{ Path='HKLM:\SYSTEM\CurrentControlSet\Services\NlaSvc\Parameters\Internet'; Name='EnableActiveProbing'; Value=0 },
    @{ Path='HKLM:\Software\Policies\Microsoft\Windows\NetworkConnectivityStatusIndicator'; Name='NoActiveProbe'; Value=1 },
    @{ Path='HKLM:\Software\Policies\Microsoft\Windows\NetworkConnectivityStatusIndicator'; Name='DisablePassivePolling'; Value=1 }
)
if ($Mode -eq 'Disable') {
    if (!(Test-Path -LiteralPath $backupPath)) {
        $original = foreach ($setting in $settings) {
            $key = Get-Item -LiteralPath $setting.Path -ErrorAction SilentlyContinue
            $exists = $key -and $key.GetValueNames() -contains $setting.Name
            @{ Path=$setting.Path; Name=$setting.Name; Exists=[bool]$exists;
               Value=$(if ($exists) { $key.GetValue($setting.Name) } else { $null });
               Kind=$(if ($exists) { $key.GetValueKind($setting.Name).ToString() } else { 'DWord' }) }
        }
        New-Item -ItemType Directory -Path (Split-Path -Parent $backupPath) -Force | Out-Null
        $original | ConvertTo-Json | Set-Content -LiteralPath $backupPath -Encoding UTF8
    }
    foreach ($setting in $settings) {
        New-Item -Path $setting.Path -Force | Out-Null
        New-ItemProperty -LiteralPath $setting.Path -Name $setting.Name -Value $setting.Value -PropertyType DWord -Force | Out-Null
    }
} else {
    if (!(Test-Path -LiteralPath $backupPath)) { throw 'Original settings backup not found.' }
    $original = Get-Content -LiteralPath $backupPath -Raw | ConvertFrom-Json
    foreach ($setting in $original) {
        if ($setting.Exists) {
            New-Item -Path $setting.Path -Force | Out-Null
            New-ItemProperty -LiteralPath $setting.Path -Name $setting.Name -Value $setting.Value -PropertyType $setting.Kind -Force | Out-Null
        } else {
            Remove-ItemProperty -LiteralPath $setting.Path -Name $setting.Name -ErrorAction SilentlyContinue
        }
    }
}
Write-Output 'Settings updated. Restart Windows to apply consistently.'
