import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import IsolatedTestEnv, _LOCAL_OPENER

PERF_DIR = Path(__file__).resolve().parent
K6_EXE = PERF_DIR / "bin" / "k6.exe"
RESULTS_DIR = PERF_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def api_post(path: str, token: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"http://localhost:3000{path}",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with _LOCAL_OPENER.open(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


class ResourceMonitor:
    def __init__(self, pid: int):
        self.pid = pid
        self.stop_event = threading.Event()
        self.samples = []
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        try:
            proc = psutil.Process(self.pid)
            proc.cpu_percent(interval=None)
            psutil.cpu_percent(interval=None)
        except Exception:
            return
        while not self.stop_event.is_set():
            try:
                sys_cpu = psutil.cpu_percent(interval=1.0)
                proc_cpu = proc.cpu_percent(interval=None)
                mem_mb = proc.memory_info().rss / (1024 * 1024)
                self.samples.append({"sys_cpu": sys_cpu, "proc_cpu": proc_cpu, "proc_mem_mb": mem_mb})
            except Exception:
                break

    def start(self):
        self.thread.start()

    def stop(self) -> dict:
        self.stop_event.set()
        self.thread.join(timeout=3)
        if not self.samples:
            return {}
        return {
            "sample_count": len(self.samples),
            "avg_sys_cpu_pct": round(sum(s["sys_cpu"] for s in self.samples) / len(self.samples), 2),
            "max_sys_cpu_pct": round(max(s["sys_cpu"] for s in self.samples), 2),
            "avg_backend_cpu_pct": round(sum(s["proc_cpu"] for s in self.samples) / len(self.samples), 2),
            "max_backend_cpu_pct": round(max(s["proc_cpu"] for s in self.samples), 2),
            "avg_backend_rss_mb": round(sum(s["proc_mem_mb"] for s in self.samples) / len(self.samples), 2),
            "max_backend_rss_mb": round(max(s["proc_mem_mb"] for s in self.samples), 2),
        }


def run_k6_scenario(name: str, script_path: Path, env_vars: dict, backend_pid: int) -> dict:
    summary_file = RESULTS_DIR / f"k6_{name}.json"
    cmd = [
        str(K6_EXE),
        "run",
        "--summary-trend-stats=avg,min,med,max,p(90),p(95),p(99)",
        f"--summary-export={summary_file}",
        str(script_path),
    ]
    env = os.environ.copy()
    env.update({k: str(v) for k, v in env_vars.items()})

    mon = ResourceMonitor(backend_pid)
    mon.start()
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    elapsed = time.perf_counter() - t0
    res_stats = mon.stop()

    print(f"=== k6 scenario: {name} (exit={proc.returncode}, elapsed={elapsed:.1f}s) ===")
    # k6 returns 99 if a proposed threshold fails; 0 means all thresholds passed.
    threshold_breached = proc.returncode == 99
    if proc.returncode not in (0, 99):
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        raise RuntimeError(f"k6 {name} failed unexpectedly with exit code {proc.returncode}")

    summary = json.loads(summary_file.read_text(encoding="utf-8"))
    summary["_meta"] = {
        "scenario": name,
        "exit_code": proc.returncode,
        "threshold_breached": threshold_breached,
        "wall_time_s": round(elapsed, 2),
        "resource_usage": res_stats,
    }
    summary_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main():
    env = IsolatedTestEnv(with_frontend=False)
    all_summaries = {}
    try:
        env.start()
        host = env.create_test_user("k6_host")
        cand = env.create_test_user("k6_cand")

        # Seed 5 active sessions and 3 completed sessions in isolated DB so read queries hit real docs
        host_jwt = env.mint_session_jwt(host["session_id"], expires_in_seconds=600)
        cand_jwt = env.mint_session_jwt(cand["session_id"], expires_in_seconds=600)

        seeded_active_ids = []
        for i in range(5):
            res = api_post("/api/sessions", host_jwt, {"problem": f"Two Sum", "difficulty": "easy"})
            seeded_active_ids.append(res["session"]["_id"])
        for i in range(3):
            res = api_post("/api/sessions", host_jwt, {"problem": "Valid Palindrome", "difficulty": "easy"})
            sid = res["session"]["_id"]
            api_post(f"/api/sessions/{sid}/join", cand_jwt, {})
            api_post(f"/api/sessions/{sid}/end", host_jwt, {})

        target_sid = seeded_active_ids[0]
        # Warm up backend protectRoute cache/user record for host
        urllib.request.Request("http://localhost:3000/api/sessions/active", headers={"Authorization": f"Bearer {host_jwt}"})

        # Progressive load scenarios on Read + Auth endpoints
        scenarios = [
            ("read_vu1_baseline", 1, "5s", "20s", "5s"),
            ("read_vu5_light", 5, "5s", "25s", "5s"),
            ("read_vu10_moderate", 10, "10s", "25s", "5s"),
            ("read_vu25_higher", 25, "15s", "30s", "10s"),
        ]

        for name, vus, ramp_up, steady, ramp_down in scenarios:
            fresh_jwt = env.mint_session_jwt(host["session_id"], expires_in_seconds=600)
            s = run_k6_scenario(
                name,
                PERF_DIR / "k6" / "api_load.js",
                {
                    "BASE_URL": "http://localhost:3000",
                    "AUTH_TOKEN": fresh_jwt,
                    "SESSION_ID": target_sid,
                    "TARGET_VUS": vus,
                    "RAMP_UP": ramp_up,
                    "STEADY": steady,
                    "RAMP_DOWN": ramp_down,
                },
                env.backend_proc.pid,
            )
            all_summaries[name] = s

        # Controlled write lifecycle tests (Stream-backed endpoints: create -> join -> end)
        write_scenarios = [
            ("write_vu1_baseline", 1, 5),
            ("write_vu5_light", 5, 10),
        ]
        for name, vus, iters in write_scenarios:
            h_jwt = env.mint_session_jwt(host["session_id"], expires_in_seconds=600)
            c_jwt = env.mint_session_jwt(cand["session_id"], expires_in_seconds=600)
            s = run_k6_scenario(
                name,
                PERF_DIR / "k6" / "session_write_load.js",
                {
                    "BASE_URL": "http://localhost:3000",
                    "HOST_TOKEN": h_jwt,
                    "CAND_TOKEN": c_jwt,
                    "TARGET_VUS": vus,
                    "ITERATIONS": iters,
                },
                env.backend_proc.pid,
            )
            all_summaries[name] = s

        (RESULTS_DIR / "k6_all_summaries.json").write_text(json.dumps(all_summaries, indent=2), encoding="utf-8")
        print("All k6 scenarios completed and saved to performance-tests/results/k6_all_summaries.json")
    finally:
        env.stop()


if __name__ == "__main__":
    main()
