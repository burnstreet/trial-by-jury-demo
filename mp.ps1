# Engine commands for this production: forwards to the engine next to this repo, with this repo as content root.
$engine = Join-Path $PSScriptRoot '../musical-practice/mp.ps1'
if (-not (Test-Path $engine)) {
  Write-Host "engine not found at ${engine}: clone https://github.com/burnstreet/musical-practice next to this repo" -ForegroundColor Red
  exit 1
}
& $engine -Content $PSScriptRoot @args
exit $LASTEXITCODE
