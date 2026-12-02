$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($PSScriptRoot)
$app = Join-Path $root 'CampusNet.exe'
$manifest = Join-Path $root 'installed-files.txt'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'CampusNet.lnk'
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\SZCUCampusNet'

try {
    $files = @(Get-Content -LiteralPath $manifest -Encoding UTF8 | ForEach-Object {
        $path = [IO.Path]::GetFullPath((Join-Path $root $_))
        if (-not $path.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Invalid installation manifest.'
        }
        $path
    })
    if (Get-Process CampusNet -ErrorAction SilentlyContinue | Where-Object Path -eq $app) {
        throw 'Close CampusNet before uninstalling.'
    }
    $task = Get-ScheduledTask -TaskName 'SZCUCampusNet' -TaskPath '\' -ErrorAction SilentlyContinue
    if ($task -and @($task.Actions | Where-Object Execute -eq $app).Count) {
        Unregister-ScheduledTask -TaskName 'SZCUCampusNet' -TaskPath '\' -Confirm:$false
    }
    if (Test-Path -LiteralPath $shortcut) {
        $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
        if ($link.TargetPath -eq $app) { Remove-Item -LiteralPath $shortcut }
    }
    $shell = New-Object -ComObject WScript.Shell
    Get-ChildItem -LiteralPath $root -File -Filter '*.lnk' | ForEach-Object {
        if ($shell.CreateShortcut($_.FullName).TargetPath -eq $app) {
            Remove-Item -LiteralPath $_.FullName
        }
    }
    $logs = Join-Path $root 'logs'
    if ((Test-Path -LiteralPath $logs -PathType Container) -and
        -not ((Get-Item -LiteralPath $logs -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        $data = Join-Path (Split-Path -Parent $root) 'CampusNet-ArchivedLogs'
        [IO.Directory]::CreateDirectory($data) | Out-Null
        [IO.Directory]::Move($logs, (Join-Path $data ([Guid]::NewGuid().ToString('N'))))
    }
    $dirs = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($file in $files) {
        if (Test-Path -LiteralPath $file -PathType Leaf) { Remove-Item -LiteralPath $file }
        $parent = [IO.Path]::GetDirectoryName($file)
        while ($parent -ne $root) {
            $null = $dirs.Add($parent)
            $parent = [IO.Path]::GetDirectoryName($parent)
        }
    }
    Remove-Item -LiteralPath $manifest
    foreach ($dir in @($dirs) | Sort-Object Length -Descending) {
        if ((Test-Path -LiteralPath $dir) -and -not (Get-ChildItem -LiteralPath $dir -Force | Select-Object -First 1)) {
            [IO.Directory]::Delete($dir)
        }
    }
    $entry = Get-ItemProperty -LiteralPath $key -ErrorAction SilentlyContinue
    if ($entry.InstallLocation -eq $root) { [Microsoft.Win32.Registry]::CurrentUser.DeleteSubKeyTree($key.Substring(6)) }
    if (-not (Get-ChildItem -LiteralPath $root -Force | Select-Object -First 1)) { [IO.Directory]::Delete($root) }
} catch {
    Add-Type -AssemblyName System.Windows.Forms
    [void][Windows.Forms.MessageBox]::Show($_.Exception.Message, 'CampusNet')
    exit 1
}
