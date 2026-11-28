<#  Stop only BISHWA AI STUDIO's own backend: python processes whose command line runs this repo's backend\run.py.
    Ollama is left running (other tools may use it); pass -Ollama to also unload the model from memory.  #>
param([switch]$Ollama)
$Root = $PSScriptRoot
$RunPy = Join-Path $Root 'backend\run.py'
$PidFile = Join-Path $Root 'storage\app.pid'
if ($Ollama) {
  try { Invoke-RestMethod -Method Post http://127.0.0.1:11434/api/generate -Body '{"model":"qwen3.5:4b","keep_alive":0}' -ContentType 'application/json' | Out-Null; Write-Host 'Model unloaded.' } catch {}
}
# uv's venv python.exe is a launcher that starts the real interpreter as a child; both carry run.py on the command line.
$procs = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($RunPy) }
if (-not $procs) { Write-Host 'BISHWA AI STUDIO is not running.' }
foreach ($p in $procs) { Stop-Process -Id $p.ProcessId -ErrorAction SilentlyContinue; Write-Host "Stopped PID $($p.ProcessId)" }
Remove-Item $PidFile -ErrorAction SilentlyContinue
if ($procs) { Write-Host 'Interrupted tasks resume automatically on next start.' }
