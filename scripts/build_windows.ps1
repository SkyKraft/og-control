# Build OG Control for Windows: dist\OG Control\ and its installer, dist\OG-Control-<version>-Setup.exe.
# Run on Windows, with git, Python 3.12 (python-rtmidi has no Windows wheel for 3.13 yet) and
# Inno Setup 6 installed. PyInstaller can't build for Windows from a Mac.
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Split-Path $PSScriptRoot -Parent)
$Version = (Select-String -Path mk3_platform.py -Pattern '^VERSION = "(.+)"').Matches[0].Groups[1].Value
$Commit = (Select-String -Path scripts/install_abletonosc.sh -Pattern '^COMMIT=(.+)').Matches[0].Groups[1].Value
New-Item -ItemType Directory -Force build | Out-Null

Write-Host "== Python 3.12 and packages"
if (-not (Test-Path build\venv\Scripts\python.exe)) { py -3.12 -m venv build\venv }
$Python = "build\venv\Scripts\python.exe"
& $Python -m pip install --quiet --disable-pip-version-check -r requirements.txt -r app\requirements-windows.txt
if ($LASTEXITCODE) { throw "pip failed" }

Write-Host "== The Ableton Live script (AbletonOSC + this project's patches)"
Remove-Item -Recurse -Force build\AbletonOSC, build\AbletonOSC-work -ErrorAction SilentlyContinue
git -c core.autocrlf=false clone --quiet https://github.com/ideoforms/AbletonOSC.git build\AbletonOSC-work
git -C build\AbletonOSC-work -c core.autocrlf=false checkout --quiet $Commit
git -C build\AbletonOSC-work apply --whitespace=nowarn "$PWD\ableton\abletonosc-mk3.patch"
if ($LASTEXITCODE) { throw "the AbletonOSC patch didn't apply" }
Copy-Item -Recurse build\AbletonOSC-work build\AbletonOSC
Remove-Item -Recurse -Force build\AbletonOSC\.git, build\AbletonOSC\.github, build\AbletonOSC\tests -ErrorAction SilentlyContinue

Write-Host "== Icon"
& $Python -c "from PIL import Image; Image.open('app/icon.icns').convert('RGBA').save('app/icon.ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"

Write-Host "== dist\OG Control"
& "build\venv\Scripts\pyinstaller.exe" --noconfirm --clean --log-level WARN --distpath dist --workpath build\pyinstaller app\og_control_win.spec
if ($LASTEXITCODE) { throw "PyInstaller failed" }

Write-Host "== Installer"
$Iscc = Get-ChildItem "${env:ProgramFiles(x86)}\Inno Setup *\ISCC.exe", "$env:ProgramFiles\Inno Setup *\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup *\ISCC.exe" -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if (-not $Iscc) { throw "Inno Setup isn't installed" }
& $Iscc /Q "/DVersion=$Version" app\og_control.iss
if ($LASTEXITCODE) { throw "Inno Setup failed" }
Write-Host "Built dist\OG-Control-$Version-Setup.exe"
