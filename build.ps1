$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m unittest -v
if ($LASTEXITCODE) { throw "Tests failed" }
python -m PyInstaller --noconfirm --clean --onedir --windowed --name WUDiskMonitor monitor.py
if ($LASTEXITCODE) { throw "Build failed" }
$dir = "dist\WUDiskMonitor"
Copy-Item README.md,LICENSE,NOTICE.md $dir
$py = python -c "import sys;print(sys.base_prefix)"
Copy-Item "$py\LICENSE.txt" "$dir\Python-LICENSE.txt"
Copy-Item "$py\tcl\tcl8.6\license.terms" "$dir\Tcl-license.txt"
Copy-Item "$py\tcl\tk8.6\license.terms" "$dir\Tk-license.txt"
$env:LOCALAPPDATA = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
$p = Start-Process "$dir\WUDiskMonitor.exe" -ArgumentList "--smoke" -PassThru
if (!$p.WaitForExit(30000) -or $p.ExitCode -ne 0) { throw "Startup failed" }
Compress-Archive -Path $dir -DestinationPath dist\WU-Disk-Monitor-1.0.0-win64.zip -Force
Get-FileHash dist\*.zip
