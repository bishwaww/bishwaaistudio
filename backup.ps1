<#  Back up the SQLite database (consistent online copy) and project metadata. Media files are not copied.  #>
param([string]$Dest = (Join-Path $PSScriptRoot 'backups'))
$Root = $PSScriptRoot
$Py = Join-Path $Root 'backend\.venv\Scripts\python.exe'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$dir = Join-Path $Dest $stamp
New-Item -ItemType Directory -Force $dir | Out-Null
& $Py -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" (Join-Path $Root 'storage\studio.db') (Join-Path $dir 'studio.db')
Copy-Item (Join-Path $Root '.env.example') $dir
if (Test-Path (Join-Path $Root 'workflows')) { Copy-Item (Join-Path $Root 'workflows') $dir -Recurse }
Get-ChildItem (Join-Path $Root 'storage\projects') -Filter *.json -Recurse -ErrorAction SilentlyContinue | Copy-Item -Destination $dir
Write-Host "Backup written to $dir"
Write-Host "Restore: stop.ps1, then copy $dir\studio.db over storage\studio.db, then start.ps1"
