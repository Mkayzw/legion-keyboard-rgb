# Builds dist\KeyboardRGB\KeyboardRGB.exe. Quit the app from its tray icon first. Needs Python 3.14.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$py = '.\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    python -m venv .venv
    & $py -m pip install --only-binary :all: --no-binary proxy_tools -r requirements.txt
    if ($LASTEXITCODE) { throw 'Installing the packages failed.' }
}
& $py engine.py test; if ($LASTEXITCODE) { throw 'Checks failed.' }
& $py make_icon.py; if ($LASTEXITCODE) { throw 'Drawing the icon failed.' }
& $py -m PyInstaller --noconfirm --log-level WARN --windowed --name KeyboardRGB --icon ui\app.ico --add-data 'ui;ui' --exclude-module tkinter --exclude-module PIL app.py
if ($LASTEXITCODE) { throw 'Build failed.' }
'Built dist\KeyboardRGB\KeyboardRGB.exe'
