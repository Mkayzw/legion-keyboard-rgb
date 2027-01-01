# Adds Keyboard RGB to the Start menu, starts it with Windows, and opens it now. Undo: .\install.ps1 -Remove
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$exe = Join-Path $PSScriptRoot 'dist\KeyboardRGB\KeyboardRGB.exe'
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Keyboard RGB.lnk'
$old = Join-Path ([Environment]::GetFolderPath('Startup')) 'Keyboard RGB.lnk'
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if (Test-Path $old) { Remove-Item $old }
if ($Remove) {
    if (Test-Path $menu) { Remove-Item $menu }
    Remove-ItemProperty $run -Name KeyboardRGB -ErrorAction SilentlyContinue
    'Removed from the Start menu and from startup.'; return
}
if (-not (Test-Path $exe)) { throw 'Run build.ps1 first.' }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($menu)
$s.TargetPath = $exe; $s.WorkingDirectory = Split-Path $exe; $s.Save()
Set-ItemProperty $run -Name KeyboardRGB -Value "`"$exe`" tray"
Start-Process $exe
'Installed. Find "Keyboard RGB" in the Start menu.'
