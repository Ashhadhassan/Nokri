<#
.SYNOPSIS
    One-command local run of the Resume-to-Job Matcher (no Docker).

.DESCRIPTION
    1. Finds Python 3.12 and creates .venv if it is missing.
    2. Installs CPU torch + the runtime requirements, only when they changed
       (a stamp in .venv records a hash of the requirements files).
    3. Builds the TF-IDF/FAISS artifacts and the re-ranker job-vector cache
       only when files in models/ are missing.
    4. With Node.js 20.19+: runs `npm ci` in web/ when package-lock.json changed
       and `npm run build` when the web sources changed.
    5. Starts the API in the background, waits for /health/ready, then serves the
       web app (vite preview, /api proxied to the API) on http://localhost:8501.
       Without Node (or with -Legacy) the legacy Streamlit UI runs there instead.
       Ctrl+C (or closing the UI) stops both.

    MATCHER_VENV=<dir> uses an existing virtual environment instead of .venv.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File run.ps1
    powershell -ExecutionPolicy Bypass -File run.ps1 -ApiOnly -Port 9000
    powershell -ExecutionPolicy Bypass -File run.ps1 -Legacy
    powershell -ExecutionPolicy Bypass -File run.ps1 -Smoke
#>
[CmdletBinding()]
param(
    [int]$Port = 8000,       # API port
    [int]$UiPort = 8501,     # UI port (web app, or Streamlit with -Legacy)
    [switch]$ApiOnly,        # start the API only (no UI)
    [switch]$Legacy,         # run the legacy Streamlit UI instead of the web app
    [switch]$NoBrowser,      # do not open a browser tab
    [switch]$Setup,          # install + build, then exit
    [switch]$Smoke           # install + build, start the API, run smoke checks, stop
)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
Set-Location $Root

$TorchSpec = 'torch==2.15.0'
$TorchIndex = 'https://download.pytorch.org/whl/cpu'
$ReqFiles = @('backend/requirements.txt', 'frontend/requirements.txt')
$LogDir = Join-Path $Root 'data\logs'
$WebDir = Join-Path $Root 'web'
$MinNode = [version]'20.19.0'

function Write-Step([string]$msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Fail([string]$msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }

# Run a native command and stop on a non-zero exit code.
function Invoke-Native([string]$exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { Fail "command failed ($LASTEXITCODE): $exe $($argv -join ' ')" }
}

# ---------------------------------------------------------------- .env
# Simple KEY=VALUE lines; comments and blanks ignored; real env vars win.
$EnvFile = Join-Path $Root '.env'
if (Test-Path $EnvFile) {
    foreach ($line in Get-Content $EnvFile) {
        $t = $line.Trim()
        if ($t -eq '' -or $t.StartsWith('#') -or -not $t.Contains('=')) { continue }
        $i = $t.IndexOf('=')
        $key = $t.Substring(0, $i).Trim()
        if ($key.StartsWith('export ')) { $key = $key.Substring(7).Trim() }
        $val = $t.Substring($i + 1).Trim()
        if (-not ($val.StartsWith('"') -or $val.StartsWith("'"))) { $val = ($val -replace '\s+#.*$', '') }  # inline comment
        if ($val.Length -ge 2 -and (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'")))) {
            $val = $val.Substring(1, $val.Length - 2)
        }
        if (-not [Environment]::GetEnvironmentVariable($key, 'Process')) {
            [Environment]::SetEnvironmentVariable($key, $val, 'Process')
        }
    }
}
$env:PYTHONUNBUFFERED = '1'
if (-not $env:API_URL) { $env:API_URL = "http://localhost:$Port" }

# ---------------------------------------------------------------- Python + venv
# MATCHER_VENV points at an existing virtual environment (e.g. one shared by several checkouts).
$VenvDir = Join-Path $Root '.venv'
if ($env:MATCHER_VENV) {
    $VenvDir = $env:MATCHER_VENV
    if (-not [IO.Path]::IsPathRooted($VenvDir)) { $VenvDir = Join-Path $Root $VenvDir }
}
$VenvPy = Join-Path $VenvDir 'Scripts\python.exe'
$Stamp = Join-Path $VenvDir '.matcher-deps.sha256'

function Find-Python {
    # Returns @(exe, extra-args) for Python 3.12 (3.11+ accepted with a warning).
    $candidates = @(@('py', '-3.12'), @('python', ''), @('python3', ''))
    foreach ($c in $candidates) {
        if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
        $pre = @(); if ($c[1]) { $pre = @($c[1]) }
        $ver = $null
        try { $ver = & $c[0] @pre -c 'import sys; print(sys.version_info[0], sys.version_info[1], sep=chr(46))' 2>$null } catch { continue }
        if ($LASTEXITCODE -ne 0 -or -not $ver) { continue }
        $ver = "$ver".Trim()
        if ($ver -eq '3.12') { return , @($c[0], $pre) }
        $parts = $ver.Split('.')
        if ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 11) {
            Write-Warning "Python 3.12 not found; using Python $ver from '$($c[0])' (pinned wheels are tested on 3.12)."
            return , @($c[0], $pre)
        }
    }
    return $null
}

# Without Windows long-path support, deep repo paths break the install (the longest
# file in the venv is ~160 chars below .venv\, the limit is 260).
$longPaths = 0
try { $longPaths = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -ErrorAction Stop).LongPathsEnabled } catch { }
if ($longPaths -ne 1 -and $Root.Length -gt 90 -and -not (Test-Path $Stamp)) {
    Fail ("The repository path is $($Root.Length) characters long and Windows long-path support is off, " +
          'so pip cannot install torch/streamlit. Move the repo to a shorter path (90 chars max, e.g. C:\src\Nokri) ' +
          'or enable long paths: https://pip.pypa.io/warnings/enable-long-paths')
}

if (-not (Test-Path $VenvPy)) {
    if ($env:MATCHER_VENV) { Fail "MATCHER_VENV=$($env:MATCHER_VENV) has no Scripts\python.exe" }
    $found = Find-Python
    if (-not $found) { Fail 'Python 3.12 not found. Install it from https://www.python.org/downloads/ (or: winget install Python.Python.3.12).' }
    Write-Step "Creating .venv with $($found[0]) $($found[1] -join ' ')"
    Invoke-Native $found[0] (@($found[1]) + @('-m', 'venv', $VenvDir))
}

# ---------------------------------------------------------------- dependencies
# Hashed by Python (CRLF-normalised) so run.ps1 and run.sh share the same stamp.
$hashCode = "import hashlib,sys; h=hashlib.sha256(sys.argv[1].encode()); [h.update(open(f,'rb').read().replace(b'\r\n',b'\n')) for f in sys.argv[2:]]; print(h.hexdigest())"
$want = "$(& $VenvPy -c $hashCode $TorchSpec @ReqFiles)".Trim()
if ($LASTEXITCODE -ne 0 -or -not $want) { Fail 'could not hash the requirements files' }
$have = ''
if (Test-Path $Stamp) { $have = "$(Get-Content $Stamp -Raw)".Trim() }
if ($have -ne $want) {
    Write-Step 'Installing dependencies (first run takes several minutes)'
    Invoke-Native $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '--upgrade', 'pip')
    Invoke-Native $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', $TorchSpec, '--index-url', $TorchIndex)
    $reqArgs = @(); foreach ($f in $ReqFiles) { $reqArgs += @('-r', $f) }
    Invoke-Native $VenvPy (@('-m', 'pip', 'install', '--disable-pip-version-check') + $reqArgs)
    Set-Content -Path $Stamp -Value $want -Encoding ascii
} else {
    Write-Step 'Dependencies up to date'
}

# ---------------------------------------------------------------- artifacts
# Same file names as backend/src/config.py (models_dir can be moved with MATCHER_MODELS_DIR).
$ModelsDir = Join-Path $Root 'models'
if ($env:MATCHER_MODELS_DIR) {
    $ModelsDir = $env:MATCHER_MODELS_DIR
    if (-not [IO.Path]::IsPathRooted($ModelsDir)) { $ModelsDir = Join-Path $Root $ModelsDir }
}
$built = @('tfidf_ranker.pkl', 'faiss_index.bin', 'faiss_metadata.parquet')
$missing = @($built | Where-Object { -not (Test-Path (Join-Path $ModelsDir $_)) })
if ($missing.Count -gt 0) {
    Write-Step "Building artifacts (missing: $($missing -join ', '))"
    Invoke-Native $VenvPy @('-m', 'backend.scripts.build_artifacts')
} else {
    Write-Step 'Artifacts present'
}
# The LightGBM engine encodes the corpus with bge-small once and caches the
# vectors in models/lgbm_job_vectors.npz; doing it here keeps API start-up short.
if (-not (Test-Path (Join-Path $ModelsDir 'lgbm_job_vectors.npz'))) {
    Write-Step 'Precomputing re-ranker job vectors (one-off)'
    Invoke-Native $VenvPy @('-c', "from backend.src.engines import load_engines; r = load_engines(); print('engines:', list(r.engines), r.errors)")
}

# ---------------------------------------------------------------- web app (Node)
function Get-NodeVersion {
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) { return $null }
    try { $v = "$(& node --version 2>$null)".Trim().TrimStart('v') } catch { return $null }
    if ($LASTEXITCODE -ne 0 -or -not $v) { return $null }
    try { return [version]($v -replace '[^0-9.].*$', '') } catch { return $null }
}

# Newest write time of the files the web build depends on.
function Get-WebSourceTime {
    $items = @()
    foreach ($d in @('src', 'public')) {
        $p = Join-Path $WebDir $d
        if (Test-Path $p) { $items += @(Get-ChildItem $p -Recurse -File) }
    }
    foreach ($f in @('index.html', 'package-lock.json', 'vite.config.ts', 'tsconfig.json', 'tsconfig.app.json',
                     'tsconfig.node.json', '.env', '.env.production', 'node_modules\.nokri-lock.sha256')) {
        $p = Join-Path $WebDir $f
        if (Test-Path $p) { $items += @(Get-Item $p) }
    }
    return ($items | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1).LastWriteTimeUtc
}

# npm ci when package-lock.json changed, npm run build when the sources changed.
function Initialize-Web {
    $npm = 'npm.cmd'
    if ($IsWindows -eq $false) { $npm = 'npm' }   # PowerShell 7 on Linux/macOS
    $lockWant = "$(& $VenvPy -c $hashCode 'npm-ci' (Join-Path $WebDir 'package-lock.json'))".Trim()
    $lockStamp = Join-Path $WebDir 'node_modules\.nokri-lock.sha256'
    $lockHave = ''
    if (Test-Path $lockStamp) { $lockHave = "$(Get-Content $lockStamp -Raw)".Trim() }
    Push-Location $WebDir
    try {
        if ($lockHave -ne $lockWant) {
            Write-Step 'Installing web dependencies (npm ci)'
            Invoke-Native $npm @('ci', '--no-audit', '--no-fund')
            Set-Content -Path $lockStamp -Value $lockWant -Encoding ascii
        } else {
            Write-Step 'Web dependencies up to date'
        }
        # An API started with MATCHER_API_KEYS needs a key: VITE_API_KEY, else the Streamlit API_KEY.
        if (-not $env:VITE_API_KEY -and $env:API_KEY) { $env:VITE_API_KEY = $env:API_KEY }
        $buildWant = "$(& $VenvPy -c $hashCode "vite-key:$($env:VITE_API_KEY)")".Trim()
        $buildStamp = Join-Path $WebDir 'node_modules\.nokri-build.sha256'
        $buildHave = ''
        if (Test-Path $buildStamp) { $buildHave = "$(Get-Content $buildStamp -Raw)".Trim() }
        $index = Join-Path $WebDir 'dist\index.html'
        $stale = -not (Test-Path $index)
        if (-not $stale) { $stale = (Get-WebSourceTime) -gt (Get-Item $index).LastWriteTimeUtc }
        if ($stale -or $buildHave -ne $buildWant) {
            Write-Step 'Building the web app (npm run build)'
            Invoke-Native $npm @('run', 'build')
            Set-Content -Path $buildStamp -Value $buildWant -Encoding ascii
        } else {
            Write-Step 'Web app build up to date'
        }
    } finally {
        Pop-Location
    }
}

$UiMode = 'none'
if (-not $ApiOnly -and -not $Smoke) {
    if ($Legacy) {
        $UiMode = 'streamlit'
    } else {
        $nodeVer = Get-NodeVersion
        if ($nodeVer -and $nodeVer -ge $MinNode) {
            $UiMode = 'web'
            Write-Step "Node.js $nodeVer found: preparing the web app"
            Initialize-Web
        } else {
            $why = 'Node.js was not found'
            if ($nodeVer) { $why = "Node.js $nodeVer is too old" }
            Write-Warning ("$why; the new web app needs Node.js $MinNode or newer (https://nodejs.org, " +
                           'or: winget install OpenJS.NodeJS.LTS). Falling back to the legacy Streamlit UI.')
            $UiMode = 'streamlit'
        }
    }
}

if ($Setup) { Write-Step 'Setup complete'; exit 0 }

# ---------------------------------------------------------------- servers
function Test-PortBusy([int]$p) {
    $c = New-Object System.Net.Sockets.TcpClient
    try { $c.Connect('127.0.0.1', $p); return $true } catch { return $false } finally { $c.Close() }
}
function Stop-Tree($proc) {
    if ($proc -and -not $proc.HasExited) {
        try { & taskkill.exe /PID $proc.Id /T /F 2>&1 | Out-Null } catch { }
    }
}

if (Test-PortBusy $Port) { Fail "port $Port is already in use (pick another with -Port)" }
if (-not $ApiOnly -and -not $Smoke -and (Test-PortBusy $UiPort)) { Fail "port $UiPort is already in use (pick another with -UiPort)" }

New-Item -ItemType Directory -Force $LogDir | Out-Null
$ApiOut = Join-Path $LogDir 'api.out.log'
$ApiErr = Join-Path $LogDir 'api.log'
$BaseUrl = "http://localhost:$Port"
$api = $null
$ui = $null
$exitCode = 0

try {
    Write-Step "Starting API on $BaseUrl (logs: data\logs\api.log)"
    $api = Start-Process -FilePath $VenvPy -PassThru -NoNewWindow `
        -ArgumentList @('-m', 'uvicorn', 'backend.src.api.main:app', '--host', '127.0.0.1', '--port', "$Port") `
        -RedirectStandardOutput $ApiOut -RedirectStandardError $ApiErr

    # Engines load inside the lifespan, so the port only answers once the API is ready.
    $deadline = (Get-Date).AddSeconds(600)
    $health = $null
    while ((Get-Date) -lt $deadline) {
        if ($api.HasExited) {
            Get-Content $ApiErr -Tail 30 -ErrorAction SilentlyContinue | Write-Host
            Fail "API exited during start-up (code $($api.ExitCode))"
        }
        try { $health = Invoke-RestMethod -Uri "$BaseUrl/health/ready" -TimeoutSec 5; break } catch { Start-Sleep -Seconds 2 }
    }
    if (-not $health) { Fail 'API did not become ready within 600 s (see data\logs\api.log)' }
    Write-Step "API ready: status=$($health.status) engines=$($health.engines -join ',') jobs=$($health.total_jobs_indexed)"
    if ($health.unavailable_engines) {
        $health.unavailable_engines.PSObject.Properties | ForEach-Object { Write-Warning "engine $($_.Name) unavailable: $($_.Value)" }
    }

    if ($Smoke) {
        if (Test-Path (Join-Path $Root 'backend\scripts\smoke_test.py')) {
            Write-Step 'Running backend.scripts.smoke_test'
            & $VenvPy -m backend.scripts.smoke_test --base-url $BaseUrl --all-engines
            $exitCode = $LASTEXITCODE
        } else {
            # Minimal fallback: readiness + one /rank per available engine.
            Write-Step 'Running built-in smoke checks'
            $headers = @{}
            if ($env:API_KEY) { $headers['X-API-Key'] = $env:API_KEY }
            $resume = 'Senior Python developer, 6 years building REST APIs with FastAPI and Django, SQL, Docker, AWS, machine learning with scikit-learn.'
            foreach ($eng in $health.engines) {
                try {
                    $body = @{ resume_text = $resume; top_k = 3; model = $eng } | ConvertTo-Json
                    $r = Invoke-RestMethod -Method Post -Uri "$BaseUrl/rank" -Body $body -ContentType 'application/json' -Headers $headers -TimeoutSec 60
                    if ($r.returned_count -lt 1) { throw 'no jobs returned' }
                    Write-Host ("  PASS /rank {0,-6} top: {1}" -f $eng, $r.jobs[0].title)
                } catch {
                    Write-Host "  FAIL /rank $eng : $_" -ForegroundColor Red
                    $exitCode = 1
                }
            }
            if ($health.status -ne 'ok') { Write-Host "  FAIL /health/ready status=$($health.status)" -ForegroundColor Red; $exitCode = 1 }
        }
        if ($exitCode -eq 0) { Write-Step 'Smoke checks passed' } else { Write-Host 'Smoke checks FAILED' -ForegroundColor Red }
    } elseif ($ApiOnly) {
        Write-Step "API docs: $BaseUrl/docs  (Ctrl+C to stop)"
        if (-not $NoBrowser) { Start-Process "$BaseUrl/docs" }
        Get-Content $ApiErr -Wait -Tail 0
    } else {
        if ($UiMode -eq 'web') {
            # vite preview serves web/dist and proxies /api/* to API_TARGET (see web/vite.config.ts).
            Write-Step "Starting web app on http://localhost:$UiPort  (Ctrl+C to stop both)"
            $env:API_TARGET = "http://127.0.0.1:$Port"
            $ui = Start-Process -FilePath 'node' -PassThru -NoNewWindow -WorkingDirectory $WebDir -ArgumentList @(
                'node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', "$UiPort", '--strictPort')
        } else {
            # Headless avoids Streamlit's first-run e-mail prompt; we open the browser once it is up.
            Write-Step "Starting legacy Streamlit UI on http://localhost:$UiPort  (Ctrl+C to stop both)"
            $ui = Start-Process -FilePath $VenvPy -PassThru -NoNewWindow -ArgumentList @(
                '-m', 'streamlit', 'run', 'frontend/app.py', '--server.port', "$UiPort",
                '--server.address', '127.0.0.1', '--server.headless', 'true', '--browser.gatherUsageStats', 'false')
        }
        $deadline = (Get-Date).AddSeconds(60)
        while ((Get-Date) -lt $deadline -and -not $ui.HasExited -and -not (Test-PortBusy $UiPort)) { Start-Sleep -Milliseconds 500 }
        if (-not $NoBrowser -and -not $ui.HasExited) { Start-Process "http://localhost:$UiPort" }
        while (-not $ui.HasExited -and -not $api.HasExited) { Start-Sleep -Seconds 1 }
        if ($api.HasExited) { Write-Warning 'API process exited (see data\logs\api.log)'; $exitCode = 1 }
    }
} finally {
    # Runs on normal exit, errors and Ctrl+C.
    if ($ui -and -not $ui.HasExited) { Write-Step 'Stopping UI'; Stop-Tree $ui }
    if ($api -and -not $api.HasExited) { Write-Step 'Stopping API'; Stop-Tree $api }
}
exit $exitCode
