$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python make_icon.py
if ($LASTEXITCODE) { throw "Icon generation failed" }
python -m unittest -v
if ($LASTEXITCODE) { throw "Tests failed" }
python -m PyInstaller --noconfirm --clean --onedir --windowed --icon wu.ico --add-data "wu.ico;." --add-data "wu.png;." --name WUDiskMonitor monitor.py
if ($LASTEXITCODE) { throw "Build failed" }
$dir = "dist\WUDiskMonitor"
Copy-Item README.md,LICENSE,NOTICE.md $dir
$py = python -c "import sys;print(sys.base_prefix)"
Copy-Item "$py\LICENSE.txt" "$dir\Python-LICENSE.txt"
Copy-Item Tcl-license.txt,Tk-license.txt $dir
$oldLocal = $env:LOCALAPPDATA
try {
$env:LOCALAPPDATA = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
$p = Start-Process "$dir\WUDiskMonitor.exe" -ArgumentList "--smoke" -PassThru
if (!$p.WaitForExit(30000) -or $p.ExitCode -ne 0) { throw "Startup failed" }
$data = Join-Path $env:LOCALAPPDATA "WUDiskMonitor"
$sample = New-Item -ItemType Directory -Path (Join-Path $env:LOCALAPPDATA "sample")
[IO.File]::WriteAllText("$data\daily.json", (@{ root = $sample.FullName } | ConvertTo-Json))
foreach ($bytes in @(12, 35)) {
    [IO.File]::WriteAllBytes("$sample\example.dat", [byte[]]::new($bytes))
    $p = Start-Process "$dir\WUDiskMonitor.exe" -ArgumentList "--daily" -PassThru
    if (!$p.WaitForExit(30000) -or $p.ExitCode -ne 0) { throw "Daily scan failed" }
}
python -c "import core; assert list(map(tuple,core.connect().execute('SELECT size FROM runs ORDER BY id'))) == [(12,), (35,)]"
if ($LASTEXITCODE) { throw "Daily snapshot mismatch" }
} finally {
    $env:LOCALAPPDATA = $oldLocal
}
Compress-Archive -Path $dir -DestinationPath dist\WU-Disk-Monitor-1.3.0-win64.zip -Force
Get-FileHash dist\*.zip
