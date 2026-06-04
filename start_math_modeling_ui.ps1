$ErrorActionPreference = "Stop"

$Workspace = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = "C:\Program Files\Python311\python.exe"
$Script = Join-Path $Workspace "skills\math-modeling-agent\scripts\web_app.py"

if (-not (Test-Path $Python)) {
  $Python = "python"
}

Write-Host "Starting Math Modeling Agent UI..."
Write-Host "URL: http://127.0.0.1:8765"
Write-Host "Keep this PowerShell window open while using the page."

& $Python $Script --host 127.0.0.1 --port 8765
