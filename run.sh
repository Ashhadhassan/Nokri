#!/usr/bin/env bash
# One-command local run of the Resume-to-Job Matcher (no Docker).
#
#   ./run.sh                 install if needed, build if needed, start API + UI
#   ./run.sh --api-only      API only (http://localhost:8000/docs)
#   ./run.sh --setup         install + build, then exit
#   ./run.sh --smoke         install + build, start the API, run smoke checks, stop
#   options: --port N (API, default 8000)  --ui-port N (default 8501)  --no-browser
#
# Works on Linux, macOS and Git Bash on Windows. Ctrl+C stops everything it started.
set -euo pipefail

PORT=8000
UI_PORT=8501
API_ONLY=0
NO_BROWSER=0
SETUP_ONLY=0
SMOKE=0

usage() { sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; }
while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --ui-port) UI_PORT="$2"; shift 2 ;;
    --api-only) API_ONLY=1; shift ;;
    --no-browser) NO_BROWSER=1; shift ;;
    --setup) SETUP_ONLY=1; shift ;;
    --smoke) SMOKE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

TORCH_SPEC="torch==2.15.0"
TORCH_INDEX="https://download.pytorch.org/whl/cpu"
REQ_FILES=(backend/requirements.txt frontend/requirements.txt)
STAMP=".venv/.matcher-deps.sha256"
LOG_DIR="data/logs"

step() { printf '\033[36m==> %s\033[0m\n' "$*"; }
fail() { printf '\033[31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- .env
# Simple KEY=VALUE lines; comments and blanks ignored; real env vars win.
if [ -f .env ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    line="$(printf '%s' "$line" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
    case "$line" in ''|'#'*) continue ;; *=*) ;; *) continue ;; esac
    key="${line%%=*}"; key="${key#export }"; key="$(printf '%s' "$key" | tr -d '[:space:]')"
    val="${line#*=}"; val="$(printf '%s' "$val" | sed -e 's/^[[:space:]]*//')"
    case "$val" in
      \"*\"|\'*\') val="${val:1:${#val}-2}" ;;
      *) val="$(printf '%s' "$val" | sed -e 's/[[:space:]][[:space:]]*#.*$//')" ;;  # inline comment
    esac
    [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    if [ -z "${!key:-}" ]; then export "$key=$val"; fi
  done < .env
fi
export PYTHONUNBUFFERED=1
export API_URL="${API_URL:-http://localhost:$PORT}"

# ---------------------------------------------------------------- Python + venv
if [ -x .venv/Scripts/python.exe ]; then VENV_PY=.venv/Scripts/python.exe; else VENV_PY=.venv/bin/python; fi

find_python() {
  # Prints a command for Python 3.12 (3.11+ accepted with a warning).
  local fallback="" c ver
  for c in "python3.12" "py -3.12" "python3" "python"; do
    command -v "${c%% *}" >/dev/null 2>&1 || continue
    ver="$($c -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null | tr -d '\r')" || continue
    if [ "$ver" = "3.12" ]; then echo "$c"; return 0; fi
    case "$ver" in 3.1[1-9]) [ -z "$fallback" ] && fallback="$c" ;; esac
  done
  if [ -n "$fallback" ]; then
    echo "WARNING: Python 3.12 not found; using '$fallback' (pinned wheels are tested on 3.12)." >&2
    echo "$fallback"; return 0
  fi
  return 1
}

# Without Windows long-path support, deep repo paths break the install (the longest
# file in the venv is ~160 chars below .venv/, the limit is 260).
if command -v cygpath >/dev/null 2>&1 && [ ! -f "$STAMP" ]; then
  WIN_ROOT="$(cygpath -w "$ROOT")"
  if [ ${#WIN_ROOT} -gt 90 ] && ! reg query 'HKLM\SYSTEM\CurrentControlSet\Control\FileSystem' //v LongPathsEnabled 2>/dev/null | grep -q '0x1'; then
    fail "The repository path is ${#WIN_ROOT} characters long and Windows long-path support is off, so pip cannot install torch/streamlit. Move the repo to a shorter path (90 chars max) or enable long paths: https://pip.pypa.io/warnings/enable-long-paths"
  fi
fi

if [ ! -x "$VENV_PY" ]; then
  PY_CMD="$(find_python)" || fail "Python 3.12 not found. Install it from https://www.python.org/downloads/"
  step "Creating .venv with $PY_CMD"
  $PY_CMD -m venv .venv
  if [ -x .venv/Scripts/python.exe ]; then VENV_PY=.venv/Scripts/python.exe; else VENV_PY=.venv/bin/python; fi
fi

# ---------------------------------------------------------------- dependencies
# Hashed by Python (CRLF-normalised) so run.sh and run.ps1 share the same stamp.
HASH_CODE="import hashlib,sys; h=hashlib.sha256(sys.argv[1].encode()); [h.update(open(f,'rb').read().replace(b'\r\n',b'\n')) for f in sys.argv[2:]]; print(h.hexdigest())"
WANT="$("$VENV_PY" -c "$HASH_CODE" "$TORCH_SPEC" "${REQ_FILES[@]}" | tr -d '\r\n')"
HAVE="$(tr -d '\r\n' < "$STAMP" 2>/dev/null || true)"
if [ "$WANT" != "$HAVE" ]; then
  step "Installing dependencies (first run takes several minutes)"
  "$VENV_PY" -m pip install --disable-pip-version-check --upgrade pip
  "$VENV_PY" -m pip install --disable-pip-version-check "$TORCH_SPEC" --index-url "$TORCH_INDEX"
  "$VENV_PY" -m pip install --disable-pip-version-check -r "${REQ_FILES[0]}" -r "${REQ_FILES[1]}"
  printf '%s\n' "$WANT" > "$STAMP"
else
  step "Dependencies up to date"
fi

# ---------------------------------------------------------------- artifacts
# Same file names as backend/src/config.py (models_dir can be moved with MATCHER_MODELS_DIR).
MODELS_DIR="${MATCHER_MODELS_DIR:-models}"
missing=()
for f in tfidf_ranker.pkl faiss_index.bin faiss_metadata.parquet; do
  [ -f "$MODELS_DIR/$f" ] || missing+=("$f")
done
if [ ${#missing[@]} -gt 0 ]; then
  step "Building artifacts (missing: ${missing[*]})"
  "$VENV_PY" -m backend.scripts.build_artifacts
else
  step "Artifacts present"
fi
# The LightGBM engine encodes the corpus with bge-small once and caches the
# vectors in models/lgbm_job_vectors.npz; doing it here keeps API start-up short.
if [ ! -f "$MODELS_DIR/lgbm_job_vectors.npz" ]; then
  step "Precomputing re-ranker job vectors (one-off)"
  "$VENV_PY" -c "from backend.src.engines import load_engines; r = load_engines(); print('engines:', list(r.engines), r.errors)"
fi

if [ "$SETUP_ONLY" = 1 ]; then step "Setup complete"; exit 0; fi

# ---------------------------------------------------------------- servers
port_busy() { "$VENV_PY" -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(0 if s.connect_ex(('127.0.0.1', int(sys.argv[1])))==0 else 1)" "$1"; }

# On Git Bash, $! is an MSYS pid: kill the native Windows process tree instead.
stop_pid() {
  local pid="$1"
  kill -0 "$pid" 2>/dev/null || return 0
  if [ -r "/proc/$pid/winpid" ] && command -v taskkill >/dev/null 2>&1; then
    taskkill //PID "$(cat "/proc/$pid/winpid")" //T //F >/dev/null 2>&1 || true
  fi
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}

open_url() {
  [ "$NO_BROWSER" = 1 ] && return 0
  if command -v xdg-open >/dev/null 2>&1; then xdg-open "$1" >/dev/null 2>&1 || true
  elif command -v open >/dev/null 2>&1; then open "$1" || true
  elif command -v cmd.exe >/dev/null 2>&1; then cmd.exe //c start "" "$1" || true
  fi
}

port_busy "$PORT" && fail "port $PORT is already in use (pick another with --port)"
if [ "$API_ONLY" = 0 ] && [ "$SMOKE" = 0 ] && port_busy "$UI_PORT"; then
  fail "port $UI_PORT is already in use (pick another with --ui-port)"
fi

mkdir -p "$LOG_DIR"
BASE_URL="http://localhost:$PORT"
API_PID=""
UI_PID=""
cleanup() {
  trap - EXIT INT TERM
  if [ -n "$UI_PID" ]; then step "Stopping UI"; stop_pid "$UI_PID"; fi
  if [ -n "$API_PID" ]; then step "Stopping API"; stop_pid "$API_PID"; fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

step "Starting API on $BASE_URL (logs: $LOG_DIR/api.log)"
"$VENV_PY" -m uvicorn backend.src.api.main:app --host 127.0.0.1 --port "$PORT" > "$LOG_DIR/api.log" 2>&1 &
API_PID=$!

# Engines load inside the lifespan, so the port only answers once the API is ready.
HEALTH=""
for _ in $(seq 1 300); do
  if ! kill -0 "$API_PID" 2>/dev/null; then
    tail -n 30 "$LOG_DIR/api.log" >&2; API_PID=""; fail "API exited during start-up"
  fi
  HEALTH="$("$VENV_PY" -c "import sys,urllib.request; print(urllib.request.urlopen(sys.argv[1], timeout=5).read().decode())" "$BASE_URL/health/ready" 2>/dev/null)" && break
  HEALTH=""; sleep 2
done
[ -n "$HEALTH" ] || fail "API did not become ready within 600 s (see $LOG_DIR/api.log)"
step "API ready: $HEALTH"

if [ "$SMOKE" = 1 ]; then
  rc=0
  if [ -f backend/scripts/smoke_test.py ]; then
    step "Running backend.scripts.smoke_test"
    "$VENV_PY" -m backend.scripts.smoke_test --base-url "$BASE_URL" --all-engines || rc=$?
  else
    # Minimal fallback: readiness + one /rank per available engine.
    step "Running built-in smoke checks"
    "$VENV_PY" - "$BASE_URL" <<'PY' || rc=$?
import json, os, sys, urllib.request
base = sys.argv[1]
headers = {"Content-Type": "application/json"}
if os.environ.get("API_KEY"):
    headers["X-API-Key"] = os.environ["API_KEY"]
health = json.load(urllib.request.urlopen(base + "/health/ready", timeout=10))
ok = health.get("status") == "ok"
print(f"  {'PASS' if ok else 'FAIL'} /health/ready status={health.get('status')} engines={health['engines']}")
resume = ("Senior Python developer, 6 years building REST APIs with FastAPI and Django, "
          "SQL, Docker, AWS, machine learning with scikit-learn.")
for eng in health["engines"]:
    body = json.dumps({"resume_text": resume, "top_k": 3, "model": eng}).encode()
    try:
        req = urllib.request.Request(base + "/rank", data=body, headers=headers, method="POST")
        r = json.load(urllib.request.urlopen(req, timeout=60))
        assert r["returned_count"] >= 1, "no jobs returned"
        print(f"  PASS /rank {eng:<6} top: {r['jobs'][0]['title']}")
    except Exception as e:
        ok = False
        print(f"  FAIL /rank {eng}: {e}")
sys.exit(0 if ok else 1)
PY
  fi
  if [ "$rc" = 0 ]; then step "Smoke checks passed"; else echo "Smoke checks FAILED" >&2; fi
  exit "$rc"
fi

if [ "$API_ONLY" = 1 ]; then
  step "API docs: $BASE_URL/docs  (Ctrl+C to stop)"
  open_url "$BASE_URL/docs"
  wait "$API_PID"
  exit $?
fi

# Headless avoids Streamlit's first-run e-mail prompt; we open the browser once it is up.
step "Starting UI on http://localhost:$UI_PORT  (Ctrl+C to stop both)"
"$VENV_PY" -m streamlit run frontend/app.py --server.port "$UI_PORT" \
  --server.address 127.0.0.1 --server.headless true --browser.gatherUsageStats false &
UI_PID=$!
for _ in $(seq 1 120); do
  port_busy "$UI_PORT" && break
  kill -0 "$UI_PID" 2>/dev/null || break
  sleep 0.5
done
open_url "http://localhost:$UI_PORT"
# Return as soon as either process exits; the EXIT trap stops the other.
while kill -0 "$UI_PID" 2>/dev/null && kill -0 "$API_PID" 2>/dev/null; do sleep 1; done
