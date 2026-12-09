# Build TeknaClip untuk Windows (x64): engine (PyInstaller) + ffmpeg/ffprobe/deno + installer .exe (NSIS).
# Jalankan di Windows 10/11 dari folder project:
#   powershell -ExecutionPolicy Bypass -File scripts\build-windows.ps1
# Prasyarat (sekali saja):
#   winget install Python.Python.3.12 OpenJS.NodeJS.LTS Rustlang.Rustup Microsoft.VisualStudio.2022.BuildTools
#   (Build Tools: centang "Desktop development with C++")  lalu: rustup default stable-msvc
# Hasil: app\src-tauri\target\release\bundle\nsis\TeknaClip_<versi>_x64-setup.exe

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$Triple = "x86_64-pc-windows-msvc"
$Bin = "app\src-tauri\binaries"
$Vendor = "vendor\windows-x64"
New-Item -ItemType Directory -Force -Path $Bin, $Vendor | Out-Null

function Need($cmd, $hint) {
  if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd tidak ditemukan. $hint" }
}
# Python 3.12: lewat launcher `py` (instalasi winget/python.org) atau `python` (GitHub Actions)
$Py = $null
if (Get-Command py -ErrorAction SilentlyContinue) { try { & py -3.12 -c "import sys" 2>$null; if ($LASTEXITCODE -eq 0) { $Py = @("py", "-3.12") } } catch {} }
if (-not $Py -and (Get-Command python -ErrorAction SilentlyContinue)) {
  $v = & python -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
  if ($v -and [version]$v -ge [version]"3.11") { $Py = @("python") }
}
if (-not $Py) { throw "Python 3.12 tidak ditemukan. Install: winget install Python.Python.3.12" }
Need node   "Install: winget install OpenJS.NodeJS.LTS"
Need cargo  "Install: winget install Rustlang.Rustup, lalu buka terminal baru"

# ---- 1) engine ----
Write-Host "==> build engine (PyInstaller)"
Push-Location engine
if (-not (Test-Path .venv-win\Scripts\python.exe)) { & $Py[0] $Py[1..9] -m venv .venv-win }
.\.venv-win\Scripts\python.exe -m pip install -q --upgrade pip
.\.venv-win\Scripts\python.exe -m pip install -q -r requirements.txt
.\.venv-win\Scripts\pyinstaller.exe --noconfirm --clean --onefile --name clipper-engine `
  --collect-submodules uvicorn --collect-all yt_dlp --collect-all yt_dlp_ejs `
  --add-data "assets;assets" main.py
Pop-Location
Copy-Item engine\dist\clipper-engine.exe "$Bin\clipper-engine-$Triple.exe" -Force

# ---- 2) ffmpeg + ffprobe (static, ada libass) & deno ----
if (-not (Test-Path "$Vendor\ffmpeg.exe")) {
  Write-Host "==> download ffmpeg (BtbN, GPL, win64)"
  $zip = "$env:TEMP\ffmpeg-win64.zip"
  Invoke-WebRequest "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip" -OutFile $zip
  $x = "$env:TEMP\ffmpeg-win64"; Remove-Item $x -Recurse -Force -ErrorAction SilentlyContinue
  Expand-Archive $zip $x
  $b = Get-ChildItem $x -Recurse -Filter ffmpeg.exe | Select-Object -First 1
  Copy-Item $b.FullName, (Join-Path $b.DirectoryName "ffprobe.exe") $Vendor -Force
}
if (-not (Test-Path "$Vendor\deno.exe")) {
  Write-Host "==> download deno"
  $zip = "$env:TEMP\deno-win.zip"
  Invoke-WebRequest "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip" -OutFile $zip
  Expand-Archive $zip $Vendor -Force
}

# verifikasi: ffmpeg harus punya filter subtitle (libass)
$filters = & "$Vendor\ffmpeg.exe" -hide_banner -filters 2>$null | Out-String
if ($filters -notmatch "\sass\s") { throw "ffmpeg tanpa libass → subtitle tidak bisa dirender" }
$sig = Get-AuthenticodeSignature "$Vendor\deno.exe"
Write-Host "    deno signature: $($sig.Status) ($($sig.SignerCertificate.Subject))"

foreach ($n in "ffmpeg", "ffprobe", "deno") { Copy-Item "$Vendor\$n.exe" "$Bin\$n-$Triple.exe" -Force }

# ---- 3) app + installer ----
Write-Host "==> build app (Tauri, NSIS)"
Push-Location app
npm install
npm run tauri build -- --bundles nsis
Pop-Location

$out = Get-ChildItem "app\src-tauri\target\release\bundle\nsis\*.exe" | Sort-Object LastWriteTime | Select-Object -Last 1
Write-Host ""
Write-Host "✅ selesai: $($out.FullName) ($([math]::Round($out.Length / 1MB)) MB)"
