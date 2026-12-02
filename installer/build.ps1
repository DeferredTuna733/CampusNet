$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$archive = Join-Path $root 'release\CampusNet-Windows.zip'
$output = Join-Path $root 'release\CampusNet-Setup.exe'
if (-not (Test-Path -LiteralPath $archive)) { throw 'Run build_release.py before building the installer.' }

$arguments = @(
    '/nologo', '/target:winexe', '/platform:x64', '/optimize+', '/utf8output',
    '/reference:System.IO.Compression.dll', '/reference:System.IO.Compression.FileSystem.dll',
    '/reference:System.Windows.Forms.dll', '/reference:Microsoft.CSharp.dll',
    "/resource:$archive,payload.zip", "/resource:$PSScriptRoot\Uninstall.ps1,uninstall.ps1",
    "/out:$output", (Join-Path $PSScriptRoot 'Setup.cs')
)
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed.' }
Get-Item -LiteralPath $output
