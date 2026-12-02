param([string]$LogFile, [switch]$ValidateOnly, [ValidateRange(5,90)][int]$LifetimeSeconds=30)
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $PSScriptRoot 'portal_guard.cs') -ReferencedAssemblies @('UIAutomationClient', 'UIAutomationTypes')
if ($ValidateOnly) {
    foreach ($address in @('http://www.msftconnecttest.com/redirect', 'www.msftconnecttest.com/redirect', 'http://172.16.8.22/', '172.16.8.22', 'http://172.16.8.22/0.htm')) {
        if (![PortalGuard]::AllowedAddress($address)) { throw 'Known detection address rejected.' }
    }
    foreach ($address in @('http://www.msftconnecttest.com.evil/redirect', 'http://example.com/redirect', 'http://www.msftconnecttest.com:8080/redirect', 'http://www.msftconnecttest.com/other', 'http://user@www.msftconnecttest.com/redirect', 'http://172.16.8.22.evil/', 'http://172.16.8.22:801/', 'http://172.16.8.22/3.htm', 'http://user@172.16.8.22/')) {
        if ([PortalGuard]::AllowedAddress($address)) { throw 'Unrelated address accepted.' }
    }
    Write-Output 'Guard compiled; address validation passed. No windows changed.'
    exit 0
}
if (!$LogFile) { throw 'LogFile missing.' }
[PortalGuard]::Run($LogFile, $LifetimeSeconds)
