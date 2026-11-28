<#  Start BISHWA AI STUDIO: one backend process (API :8000 + UI :3000 + task worker + scheduler).  #>
param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Py = Join-Path $Root 'backend\.venv\Scripts\python.exe'
$PidFile = Join-Path $Root 'storage\app.pid'

if (-not (Test-Path $Py)) { throw 'Python environment missing. Run setup.ps1 first.' }
if (-not (Test-Path (Join-Path $Root 'frontend\dist\index.html'))) { throw 'Frontend not built. Run setup.ps1 (or: cd frontend; npm run build).' }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Write-Warning 'FFmpeg not on PATH: rendering will fail.' }

# Already running? (match on command line: uv's python.exe is a launcher, so the exe path is not reliable)
$RunPy = Join-Path $Root 'backend\run.py'
$running = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($RunPy) }
if ($running) { Write-Host 'BISHWA AI STUDIO is already running.'; if (-not $NoBrowser) { Start-Process 'http://localhost:3000' }; exit 0 }

# Start Ollama only if it is not already serving (never start a duplicate).
try { Invoke-RestMethod http://127.0.0.1:11434/api/version -TimeoutSec 3 | Out-Null }
catch {
  $ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
  if (-not $ollama -and (Test-Path "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe")) { $ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" }
  if ($ollama) { Write-Host 'Starting Ollama...'; Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden; Start-Sleep 3 }
  else { Write-Warning 'Ollama not installed: AI writing steps will fail (see docs/TROUBLESHOOTING.md).' }
}

$log = Join-Path $Root 'storage\app.log'
Write-Host 'Starting BISHWA AI STUDIO backend...'
$p = Start-Process $Py -ArgumentList "`"$Root\backend\run.py`"" -WorkingDirectory "$Root\backend" -WindowStyle Hidden `
  -RedirectStandardOutput $log -RedirectStandardError "$log.err" -PassThru
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep 1
  try { $h = Invoke-RestMethod http://127.0.0.1:8000/api/health -TimeoutSec 2; break } catch { if ($p.HasExited) { Get-Content "$log.err" -Tail 30; throw 'Backend failed to start.' } }
}
if (-not $h) { Get-Content "$log.err" -Tail 30; throw 'Backend did not become healthy in 30 s.' }
Write-Host "  UI:      http://localhost:3000"
Write-Host "  API:     http://127.0.0.1:8000/api/health"
Write-Host "  Ollama:  $(if ($h.ollama) { "running $($h.ollama_version)" } else { 'NOT reachable' }) | model installed: $($h.model_installed) | NVENC: $($h.nvenc)"
if (-not $NoBrowser) { Start-Process 'http://localhost:3000' }
