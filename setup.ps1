<#
  BISHWA AI STUDIO - idempotent setup.
  Safe to re-run. Never needs admin for workspace steps. Asks before large downloads / installs.
  Usage:  powershell -File .\setup.ps1            (interactive)
          powershell -File .\setup.ps1 -Yes       (pre-approve Ollama install + qwen3.5:4b download)
#>
param([switch]$Yes, [switch]$SkipModel)
$ErrorActionPreference = 'Continue'  # native tools (uv, npm, ollama) write progress to stderr; we check $LASTEXITCODE instead
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }
$Root = $PSScriptRoot
Set-Location $Root

function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Ok($m) { Write-Host "  [ok] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "  [!] $m" -ForegroundColor Yellow }
function Ask($q) { if ($Yes) { return $true }; return (Read-Host "$q [y/N]") -match '^(y|yes)$' }
function Have($c) { return [bool](Get-Command $c -ErrorAction SilentlyContinue) }

Step 'Hardware'
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$cs = Get-CimInstance Win32_ComputerSystem
Ok "$($cpu.Name) ($($cpu.NumberOfCores)C/$($cpu.NumberOfLogicalProcessors)T), RAM $([math]::Round($cs.TotalPhysicalMemory/1GB,1)) GB"
if (Have nvidia-smi) { nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader | ForEach-Object { Ok "GPU: $_" } } else { Warn 'nvidia-smi not found: GPU features limited, CPU encoding will be used' }
$drive = (Get-Item $Root).PSDrive
$freeGB = [math]::Round((Get-PSDrive $drive.Name).Free / 1GB, 1)
Ok "Free space on drive $($drive.Name): $freeGB GB"
if ($freeGB -lt 8) { Warn 'Less than 8 GB free: rendering and model downloads may fail' }

Step 'Prerequisites'
foreach ($c in 'git', 'node', 'npm', 'ffmpeg', 'ffprobe') { if (Have $c) { Ok "$c found" } else { Warn "$c missing" } }
if (-not (Have ffmpeg)) {
  if (Ask 'Install FFmpeg (Gyan.FFmpeg, ~200 MB) with winget?') { winget install --id Gyan.FFmpeg -e --source winget --accept-package-agreements }
  else { throw 'FFmpeg is required for video rendering.' }
}
if (-not (Have node)) { throw 'Node.js 20+ is required (https://nodejs.org). Install it and re-run.' }
if (-not (Have uv)) {
  if (Ask 'Install uv (Python manager, ~30 MB) with winget?') { winget install --id astral-sh.uv -e --source winget --accept-package-agreements; $env:Path += ";$env:LOCALAPPDATA\Microsoft\WinGet\Links" }
  else { throw 'uv is required to create the Python environment.' }
}

Step 'Ollama'
$ollamaExe = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if (-not $ollamaExe -and (Test-Path "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe")) { $ollamaExe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" }
if (-not $ollamaExe) {
  if (Ask 'Install Ollama (official, ~1-2 GB) with winget?') {
    winget install --id Ollama.Ollama -e --source winget --accept-package-agreements
    $ollamaExe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
  } else { Warn 'Skipping Ollama: AI writing steps will not work until it is installed.' }
}
if ($ollamaExe) {
  Ok (& $ollamaExe --version)
  try { Invoke-RestMethod http://127.0.0.1:11434/api/version -TimeoutSec 3 | Out-Null; Ok 'Ollama server running' }
  catch { Warn 'Starting Ollama server'; Start-Process $ollamaExe -ArgumentList 'serve' -WindowStyle Hidden; Start-Sleep 4 }
  $models = (& $ollamaExe list) -join "`n"
  if (-not $SkipModel -and $models -notmatch 'qwen3\.5:4b') {
    if ($freeGB -lt 6) { Warn 'Not enough disk for qwen3.5:4b (~3.4 GB). Free space and re-run.' }
    elseif (Ask 'Download qwen3.5:4b (~3.4 GB) from the official Ollama library?') { & $ollamaExe pull qwen3.5:4b }
  }
  if ((& $ollamaExe list) -join "`n" -match 'qwen3\.5:4b') {
    $body = '{"model":"qwen3.5:4b","messages":[{"role":"user","content":"Reply with LOCAL_AI_READY"}],"stream":false,"think":false,"options":{"num_predict":16}}'
    try {
      $r = Invoke-RestMethod -Method Post http://127.0.0.1:11434/api/chat -Body $body -ContentType 'application/json' -TimeoutSec 300
      if ($r.message.content -match 'LOCAL_AI_READY') { Ok 'qwen3.5:4b answered LOCAL_AI_READY' } else { Warn "Model test returned: $($r.message.content)" }
    } catch { Warn "Model test failed: $_" }
  }
}

Step 'Python environment'
Push-Location backend
if (-not (Test-Path .venv)) { uv venv --python 3.12 .venv }
uv pip install --python .venv\Scripts\python.exe -r requirements.txt; Check 'Python dependency install'
Pop-Location
Ok 'backend/.venv ready'

Step 'Frontend'
Push-Location frontend
if (-not (Test-Path node_modules)) { npm install; Check "npm install" }
npm run build; Check "Frontend build"
Pop-Location
Ok 'frontend/dist built'

Step 'Configuration & storage'
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Ok 'Created .env from .env.example' } else { Ok '.env exists (kept)' }
foreach ($d in 'brands', 'projects', 'images', 'videos', 'audio', 'proxies', 'cache', 'temporary', 'exports', 'uploads', 'fonts') {
  New-Item -ItemType Directory -Force "storage\$d" | Out-Null
}
foreach ($f in 'Nirmala.ttc', 'segoeui.ttf', 'segoeuib.ttf', 'iskpota.ttf') {
  if ((Test-Path "$env:WINDIR\Fonts\$f") -and -not (Test-Path "storage\fonts\$f")) { Copy-Item "$env:WINDIR\Fonts\$f" storage\fonts\ }
}
Ok 'Storage folders and Sinhala-capable fonts ready'

Step 'Database & health checks'
backend\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'backend'); from app.database.models import init_db; init_db(); from app.services.knowledge import seed_defaults; seed_defaults(); from app.services.ffmpeg_tools import nvenc_works; print('  NVENC:', 'working' if nvenc_works() else 'unavailable (CPU fallback)')"
Ok 'SQLite initialised (storage/studio.db)'

Write-Host "`nSetup complete. Start with:  powershell -File .\start.ps1" -ForegroundColor Green
