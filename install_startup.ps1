# Starts Keyboard RGB in the tray at sign-in, and starts it now. Undo: .\install_startup.ps1 -Remove
param([switch]$Remove)
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Keyboard RGB.lnk'
if ($Remove) { if (Test-Path $link) { Remove-Item $link }; 'Removed from startup.'; return }
$app = Join-Path $PSScriptRoot 'keyboard_rgb.pyw'
$py = (Get-Command pythonw.exe -ErrorAction Stop).Source
if (-not (Test-Path $app)) { throw "Missing $app" }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = $py; $s.Arguments = "-I `"$app`" tray"; $s.WorkingDirectory = $PSScriptRoot; $s.Save()
Start-Process $link
"Installed: $link"
