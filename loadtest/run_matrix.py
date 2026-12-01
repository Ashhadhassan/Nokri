"""
Runs the locust load test against a locally started API over a matrix of
CPU budget x ``WEB_CONCURRENCY`` x embedding backend x concurrent users, and
writes a JSON + Markdown summary.

    python -m loadtest.run_matrix                               # default matrix
    python -m loadtest.run_matrix --cpus 1 --workers 1,2 --backends torch,onnx-int8 \\
        --users 1,2,4,8 --duration 30

The CPU budget is emulated by pinning the server (and its worker processes) to
the first N logical CPUs; locust runs pinned to the remaining CPUs. This is an
approximation of a container CPU quota, not a substitute for testing on the
target host.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
BACKENDS = {
    "torch": {"MATCHER_EMBEDDING_BACKEND": "torch"},
    "onnx-fp32": {"MATCHER_EMBEDDING_BACKEND": "onnx", "MATCHER_EMBEDDING_ONNX_QUANTIZED": "false"},
    "onnx-int8": {"MATCHER_EMBEDDING_BACKEND": "onnx", "MATCHER_EMBEDDING_ONNX_QUANTIZED": "true"},
}


def _tree(proc: psutil.Process):
    try:
        return [proc] + proc.children(recursive=True)
    except psutil.NoSuchProcess:
        return []


def _pin(proc: psutil.Process, cpus):
    for p in _tree(proc):
        try:
            p.cpu_affinity(list(cpus))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass


def _mem_mb(proc: psutil.Process) -> float:
    """Private (committed) memory of the server and its workers. Working-set RSS is not used because
    Windows trims it under memory pressure, which makes it swing by hundreds of MB between samples."""
    total = 0
    for p in _tree(proc):
        try:
            mi = p.memory_info()
            total += getattr(mi, "private", None) or p.memory_full_info().uss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return total / 2**20


def start_server(port: int, workers: int, backend: str, cpus, log_path: Path):
    threads = str(max(1, len(cpus) // workers))
    env = {**os.environ, **BACKENDS[backend], "WEB_CONCURRENCY": str(workers), "HF_HUB_OFFLINE": "1",
           "MATCHER_EMBEDDING_NUM_THREADS": threads, "OMP_NUM_THREADS": threads, "MKL_NUM_THREADS": threads,
           "TOKENIZERS_PARALLELISM": "false",
           # Measure the engines, not the rate limiter or the /rank response cache (if present).
           "MATCHER_RATE_LIMIT_REQUESTS": "0", "MATCHER_RANK_CACHE_TTL_S": "0"}
    log = open(log_path, "w")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.src.api.main:app", "--host", "127.0.0.1",
                             "--port", str(port), "--log-level", "warning", "--no-access-log"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    ps = psutil.Process(proc.pid)
    _pin(ps, cpus)
    t0 = time.time()
    while time.time() - t0 < 300:
        if proc.poll() is not None:
            raise RuntimeError(f"server exited, see {log_path}")
        _pin(ps, cpus)  # workers are spawned after the parent starts
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health/ready", timeout=2) as r:
                body = json.loads(r.read())
            # Every worker logs "Engines ready" once its models are loaded; /health only proves one is.
            loaded = log_path.read_text(errors="ignore").count("Engines ready")
            if body.get("status") == "ok" and loaded >= workers:
                _pin(ps, cpus)
                return proc, ps, time.time() - t0
        except OSError:
            pass
        time.sleep(1)
    proc.kill()
    raise RuntimeError("server did not become ready in 300 s")


def stop_server(proc):
    for p in _tree(psutil.Process(proc.pid)):
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    proc.wait(timeout=30)


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):  # locust writes "N/A" for names with no samples
        return 0.0


def _pct(xs, q) -> float:
    xs = sorted(xs)
    return float(xs[min(len(xs) - 1, int(round(q / 100 * (len(xs) - 1))))]) if xs else 0.0


def summarize(samples_path: Path, skip_s: float = 2.0) -> dict:
    """Per-endpoint stats from the per-request log; the first ``skip_s`` seconds (ramp-up) are dropped."""
    rows = []
    with open(samples_path) as f:
        for line in f:
            ts, name, ms, ok = line.rstrip("\n").rsplit(",", 3)
            rows.append((float(ts), name, float(ms), ok == "1"))
    if not rows:
        return {}
    t0 = min(r[0] for r in rows) + skip_s
    rows = [r for r in rows if r[0] >= t0]
    if not rows:
        return {}
    span = max(r[0] for r in rows) - t0 if rows else 0.0
    out = {}
    for name in sorted({r[1] for r in rows}) + ["Aggregated"]:
        sel = [r for r in rows if name == "Aggregated" or r[1] == name]
        lat = [r[2] for r in sel]
        out[name] = {"requests": len(sel), "failures": sum(not r[3] for r in sel),
                     "rps": len(sel) / span if span else 0.0, "mean": sum(lat) / len(lat),
                     "p50": _pct(lat, 50), "p95": _pct(lat, 95), "p99": _pct(lat, 99)}
    return out


def run_locust(port: int, users: int, duration: int, prefix: Path, client_cpus, engines: str) -> dict:
    samples = Path(f"{prefix}_samples.csv")
    samples.unlink(missing_ok=True)
    env = {**os.environ, "LOADTEST_ENGINES": engines, "LOADTEST_SAMPLES": str(samples)}
    cmd = [sys.executable, "-m", "locust", "-f", str(ROOT / "loadtest" / "locustfile.py"), "--headless",
           "--host", f"http://127.0.0.1:{port}", "-u", str(users), "-r", str(users), "-t", f"{duration}s",
           "--only-summary", "--stop-timeout", "10"]
    p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        psutil.Process(p.pid).cpu_affinity(list(client_cpus))
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    _, err = p.communicate(timeout=duration + 180)
    stats = summarize(samples) if samples.exists() else {}
    if not stats:
        raise RuntimeError(f"locust recorded no requests:\n{err[-2000:]}")
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cpus", default="1", help="comma list of CPU budgets (logical CPUs)")
    ap.add_argument("--workers", default="1,2", help="comma list of WEB_CONCURRENCY values")
    ap.add_argument("--backends", default="torch,onnx-int8")
    ap.add_argument("--users", default="1,2,4,8")
    ap.add_argument("--duration", type=int, default=30, help="seconds per locust run")
    ap.add_argument("--warmup", type=int, default=8, help="seconds of untimed load before each server's runs")
    ap.add_argument("--engines", default="lgbm,faiss")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--out", type=Path, default=ROOT / "loadtest" / "results")
    ap.add_argument("--resume", action="store_true", help="keep results already in the output JSON and skip them")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    raw = a.out / "raw"
    raw.mkdir(exist_ok=True)
    ncpu = psutil.cpu_count()
    results_path = a.out / "loadtest_results.json"
    results = json.loads(results_path.read_text()) if a.resume and results_path.exists() else []
    done = {(r["cpus"], r["workers"], r["backend"]) for r in results}
    for cpus in map(int, a.cpus.split(",")):
        server_cpus = list(range(ncpu - cpus, ncpu))
        client_cpus = list(range(1, ncpu - cpus)) or list(range(ncpu))
        for workers in map(int, a.workers.split(",")):
            for backend in a.backends.split(","):
                tag = f"cpu{cpus}_w{workers}_{backend}"
                if (cpus, workers, backend) in done:
                    continue
                proc, ps, ready_s = start_server(a.port, workers, backend, server_cpus, raw / f"{tag}_server.log")
                try:
                    rss_idle = _mem_mb(ps)
                    try:
                        run_locust(a.port, 2, a.warmup, raw / f"{tag}_warmup", client_cpus, a.engines)
                    except RuntimeError as e:
                        print(f"{tag}: warm-up recorded nothing ({str(e).splitlines()[0]})", flush=True)
                    for users in map(int, a.users.split(",")):
                        psutil.cpu_percent(None)
                        stats = run_locust(a.port, users, a.duration, raw / f"{tag}_u{users}", client_cpus, a.engines)
                        # Host-wide load during the run: anything well above server + client usage is noise.
                        host = {"cpu_pct": psutil.cpu_percent(None),
                                "avail_mb": round(psutil.virtual_memory().available / 2**20)}
                        rec = {"cpus": cpus, "workers": workers, "backend": backend, "users": users,
                               "ready_s": round(ready_s, 1), "mem_idle_mb": round(rss_idle),
                               "mem_after_mb": round(_mem_mb(ps)), "host": host, "stats": stats}
                        results.append(rec)
                        (a.out / "loadtest_results.json").write_text(json.dumps(results, indent=2))
                        agg = stats.get("Aggregated", {})
                        print(f"{tag} u={users}: {agg.get('rps', 0):.2f} rps  p50 {agg.get('p50')} "
                              f"p95 {agg.get('p95')} ms  fail {agg.get('failures')}  mem {rec['mem_after_mb']} MB  host cpu {host['cpu_pct']}%",
                              flush=True)
                finally:
                    stop_server(proc)
                time.sleep(2)
    (a.out / "loadtest_results.json").write_text(json.dumps(results, indent=2))
    print(f"wrote {a.out / 'loadtest_results.json'}")


if __name__ == "__main__":
    main()
