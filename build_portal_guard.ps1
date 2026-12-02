param([switch]$Force)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1') -Force
$outputDirectory = Join-Path $PSScriptRoot 'bin'
$outputPath = Join-Path $outputDirectory 'portal_guard.exe'
$stampPath = Join-Path $outputDirectory 'portal_guard.sha256'
$sources = @((Join-Path $PSScriptRoot 'portal_guard.cs'), (Join-Path $PSScriptRoot 'portal_guard_entry.cs'))
$fingerprint = (($sources | ForEach-Object { (Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash }) -join ':')
if (!$Force -and (Test-Path -LiteralPath $outputPath) -and (Test-Path -LiteralPath $stampPath)) {
    if ((Get-Content -LiteralPath $stampPath -Raw).Trim() -eq $fingerprint) { exit 0 }
}
New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null
$temporaryOutput = Join-Path $outputDirectory ('guard-build-' + [Guid]::NewGuid().ToString('N') + '.exe')
try {
    # C# using directives must precede declarations in the combined compilation.
    $entry = Get-Content -LiteralPath $sources[1] -Raw -Encoding UTF8
    $source = (Get-Content -LiteralPath $sources[0] -Raw -Encoding UTF8) + "`r`n" + ($entry -replace '(?m)^using .*;\r?\n', '')
    Add-Type -TypeDefinition $source -ReferencedAssemblies @('UIAutomationClient', 'UIAutomationTypes') -OutputAssembly $temporaryOutput -OutputType WindowsApplication
    $check = Start-Process -FilePath $temporaryOutput -ArgumentList '--validate' -WindowStyle Hidden -Wait -PassThru
    if ($check.ExitCode -ne 0) { throw 'Compiled guard validation failed.' }
    Move-Item -LiteralPath $temporaryOutput -Destination $outputPath -Force
    Set-Content -LiteralPath $stampPath -Value $fingerprint -Encoding ASCII
    Write-Output 'Windowless guard built and validated.'
} finally {
    if (Test-Path -LiteralPath $temporaryOutput) { Remove-Item -LiteralPath $temporaryOutput }
}
