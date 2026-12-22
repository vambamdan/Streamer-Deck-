# Sets up anything missing, then starts the deck server.
# Extra arguments go to the server, for example: .\start.cmd --fake
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$venv = Join-Path $root 'server\.venv'
$python = Join-Path $venv 'Scripts\python.exe'
$stamp = Join-Path $venv 'deck-stamp.txt'
$client = Join-Path $root 'client'

function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (see the messages above)." } }

# The stamp includes the folder, because a Python environment breaks when it is moved.
$wanted = "$root " + (Get-FileHash (Join-Path $root 'server\requirements.txt')).Hash
if (-not (Test-Path $stamp) -or (Get-Content $stamp -Raw).Trim() -ne $wanted) {
    Write-Host 'Setting up Python packages...'
    python -m venv --clear $venv; Assert-Ok 'Creating the Python environment'
    & $python -m pip install --quiet --disable-pip-version-check -r (Join-Path $root 'server\requirements.txt'); Assert-Ok 'Installing Python packages'
    Set-Content -Path $stamp -Value $wanted -Encoding utf8
}

# Rebuild the iPad app only when its source is newer than the last build.
$built = Get-Item (Join-Path $client 'dist\index.html') -ErrorAction SilentlyContinue
$sources = Get-ChildItem $client -File | Where-Object Name -ne 'tsconfig.tsbuildinfo'
$sources += Get-ChildItem (Join-Path $client 'src'), (Join-Path $client 'public') -Recurse -File
$newest = ($sources | Sort-Object LastWriteTime | Select-Object -Last 1).LastWriteTime
if (-not $built -or $built.LastWriteTime -lt $newest) {
    if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { $env:Path += ";$env:ProgramFiles\nodejs" }
    Write-Host 'Building the iPad app...'
    Push-Location $client
    try {
        npm.cmd ci --no-audit --no-fund --loglevel=error; Assert-Ok 'Installing the app packages'
        npm.cmd run build --silent; Assert-Ok 'Building the iPad app'
    } finally { Pop-Location }
}

Push-Location (Join-Path $root 'server')
try {
    $quickCrashes = 0
    while ($true) {
        $began = Get-Date
        & $python -m deck @args
        # 0: stopped on purpose. 2: cannot start (the reason is shown above).
        if ($LASTEXITCODE -in 0, 2) { break }
        if (((Get-Date) - $began).TotalSeconds -lt 10) { $quickCrashes++ } else { $quickCrashes = 0 }
        if ($quickCrashes -ge 3) { Write-Host 'The deck keeps crashing. See data\logs\deck.log.'; break }
        # The deck reports this itself: writing here would wait while text is selected in the window.
        $env:DECK_RESTARTED = '1'
        Start-Sleep -Milliseconds 500
    }
} finally { Pop-Location; $env:DECK_RESTARTED = $null }
exit $LASTEXITCODE
