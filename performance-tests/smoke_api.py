import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import IsolatedTestEnv, _LOCAL_OPENER

BASE_URL = "http://localhost:3000"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_NO_REDIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def api_call(method: str, path: str, token: str | None = None, body: dict | None = None, follow_redirects: bool = True) -> tuple[int, dict | str, float]:
    url = f"{BASE_URL}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    opener = _LOCAL_OPENER if follow_redirects else _NO_REDIRECT_OPENER
    t0 = time.perf_counter()
    try:
        with opener.open(req, timeout=25) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            elapsed_ms = (time.perf_counter() - t0) * 1000
            try:
                return resp.status, json.loads(raw), elapsed_ms
            except json.JSONDecodeError:
                return resp.status, raw, elapsed_ms
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        elapsed_ms = (time.perf_counter() - t0) * 1000
        try:
            return e.code, json.loads(raw), elapsed_ms
        except json.JSONDecodeError:
            return e.code, raw, elapsed_ms


def run_smoke_suite(phase: str = "pre-load") -> dict:
    env = IsolatedTestEnv(with_frontend=False)
    results = {"phase": phase, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "checks": []}

    def record(name: str, passed: bool, status: int, latency_ms: float, detail: str = ""):
        results["checks"].append(
            {
                "name": name,
                "passed": passed,
                "status": status,
                "latency_ms": round(latency_ms, 2),
                "detail": detail,
            }
        )
        mark = "PASS" if passed else "FAIL"
        print(f"[{mark}] {name} -> HTTP {status} ({latency_ms:.1f} ms) {detail}")

    try:
        env.start()
        host = env.create_test_user("smoke_host")
        cand = env.create_test_user("smoke_cand")
        host_jwt = env.mint_session_jwt(host["session_id"], expires_in_seconds=300)
        cand_jwt = env.mint_session_jwt(cand["session_id"], expires_in_seconds=300)

        # 1. Health check
        st, body, ms = api_call("GET", "/api/health")
        record("GET /api/health", st == 200 and isinstance(body, dict) and "msg" in body, st, ms)

        # 2. Auth protection check (unauthenticated)
        st, body, ms = api_call("GET", "/api/sessions/active", follow_redirects=False)
        record("Unauthenticated GET /api/sessions/active rejected", st in (401, 302, 403), st, ms)

        # 3. Host active sessions (initially empty)
        st, body, ms = api_call("GET", "/api/sessions/active", token=host_jwt)
        record("Host GET /api/sessions/active", st == 200 and isinstance(body.get("sessions"), list), st, ms)

        # 4. Stream chat token
        st, body, ms = api_call("GET", "/api/chat/token", token=host_jwt)
        record(
            "Host GET /api/chat/token",
            st == 200 and bool(body.get("token")) and body.get("userId") == host["user_id"],
            st,
            ms,
        )

        # 5. Create session
        st, body, ms = api_call("POST", "/api/sessions", token=host_jwt, body={"problem": "Two Sum", "difficulty": "easy"})
        session = body.get("session") if isinstance(body, dict) else None
        sid = session.get("_id") if session else None
        record("Host POST /api/sessions", st == 201 and bool(sid) and bool(session.get("callId")), st, ms, f"id={sid}")

        if sid:
            # 6. Get session by ID
            st, body, ms = api_call("GET", f"/api/sessions/{sid}", token=host_jwt)
            record("GET /api/sessions/:id", st == 200 and body.get("session", {}).get("_id") == sid, st, ms)

            # 7. Host cannot join own session
            st, body, ms = api_call("POST", f"/api/sessions/{sid}/join", token=host_jwt)
            record("Host self-join rejected (400)", st == 400, st, ms)

            # 8. Candidate joins session
            st, body, ms = api_call("POST", f"/api/sessions/{sid}/join", token=cand_jwt)
            record("Candidate POST /api/sessions/:id/join", st == 200 and bool(body.get("session", {}).get("participant")), st, ms)

            # 9. Non-host cannot end session
            st, body, ms = api_call("POST", f"/api/sessions/{sid}/end", token=cand_jwt)
            record("Non-host end session rejected (403)", st == 403, st, ms)

            # 10. Host ends session
            st, body, ms = api_call("POST", f"/api/sessions/{sid}/end", token=host_jwt)
            record("Host POST /api/sessions/:id/end", st == 200 and body.get("session", {}).get("status") == "completed", st, ms)

            # 11. Recent sessions includes completed session
            st, body, ms = api_call("GET", "/api/sessions/my-recent", token=host_jwt)
            found = any(s.get("_id") == sid for s in body.get("sessions", [])) if isinstance(body, dict) else False
            record("GET /api/sessions/my-recent contains ended session", st == 200 and found, st, ms)

        # 12. Code execution smoke checks (JS, Python, Java)
        for lang, code, expected in [
            ("javascript", "console.log(2 + 3);", "5"),
            ("python", "print(2 + 3)", "5"),
            ("java", "class Main { public static void main(String[] args) { System.out.println(2 + 3); } }", "5"),
        ]:
            st, body, ms = api_call("POST", "/api/code/execute", body={"language": lang, "code": code})
            ok = st == 200 and isinstance(body, dict) and body.get("success") is True and expected in (body.get("output") or "")
            record(f"POST /api/code/execute ({lang})", ok, st, ms)

    finally:
        env.stop()

    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"smoke_api_{phase}.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    passed = sum(1 for c in results["checks"] if c["passed"])
    print(f"Summary ({phase}): {passed}/{len(results['checks'])} passed -> {out_path}")
    return results


if __name__ == "__main__":
    phase = sys.argv[1] if len(sys.argv) > 1 else "pre-load"
    run_smoke_suite(phase)
