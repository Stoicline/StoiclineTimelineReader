# Windows x64 build host, CPython 3.13 x64 and py launcher.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if ($env:OS -ne 'Windows_NT' -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Windows x64 required' }
$desk = [Environment]::GetFolderPath('Desktop')
if ($PWD.Path -like 'C:\*' -and $PWD.Path -notlike "$desk\*") {throw 'Place the source on D: or the Desktop'}
$out = Join-Path (Split-Path $PWD.Path) ('StoicBuild-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
if (Test-Path -LiteralPath $out) {throw 'Build directory already exists'}
$env:STOIC_DIST=$out
$env:TMP=Join-Path $out 'temp'
$env:TEMP=$env:TMP
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
New-Item -ItemType Directory -Path $env:TMP -Force | Out-Null
py -3.13-64 -m venv "$out\builder"
if ($LASTEXITCODE) {throw 'Install CPython 3.13 x64 on the build host'}
$py=Join-Path $out 'builder\Scripts\python.exe'
function Run-BuildPython {
    & $py @args
    if ($LASTEXITCODE) {throw "Python failed: $args"}
}
Run-BuildPython -m pip install --no-cache-dir -r packaging/requirements.txt
Run-BuildPython -m unittest discover
Run-BuildPython packaging/build.py
$dist=Join-Path $out 'dist\StoiclineTimelineReader'
Run-BuildPython packaging/smoke.py "$dist\StoiclineTimelineReader.exe"
Copy-Item packaging/*.txt -Exclude requirements.txt -Destination $dist
Run-BuildPython packaging/notices.py "$dist\Notices"
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip=Join-Path $out 'StoiclineTimelineReader-V1.6-Beta1-Windows-x64.zip'
[IO.Compression.ZipFile]::CreateFromDirectory($dist,$zip,[IO.Compression.CompressionLevel]::Optimal,$true)
$hash = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLowerInvariant()
Write-Host "SHA256 $hash  $(Split-Path $zip -Leaf)"

if ($env:GITHUB_ACTIONS -eq 'true') {
    $stage = Join-Path $env:GITHUB_WORKSPACE 'release'
    New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
    Copy-Item -LiteralPath $zip -Destination $stage
    "$hash  $(Split-Path $zip -Leaf)" | Set-Content -Encoding ascii -Path (Join-Path $stage 'SHA256SUMS')
    if ((Get-FileHash -Algorithm SHA256 (Join-Path $stage (Split-Path $zip -Leaf))).Hash -ne $hash) {
        throw 'Staged archive checksum mismatch'
    }
}
foreach ($sub in @('builder','build','temp')) {
    $item = Join-Path $out $sub
    if (Test-Path -LiteralPath $item) { Remove-Item -LiteralPath $item -Recurse -Force }
}
Write-Host $zip
