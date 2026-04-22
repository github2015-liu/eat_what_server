$root = $PSScriptRoot
$uri = 'http://127.0.0.1:8090'

$running = $false
try {
  Invoke-WebRequest -UseBasicParsing -Uri "$uri/api/shops" -TimeoutSec 2 | Out-Null
  $running = $true
} catch {
  $running = $false
}

if ($running) {
  Write-Host "Admin service is already running: $uri"
  Start-Process $uri
  exit 0
}

Set-Location $root
Start-Process $uri
python .\server.py
