import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import IsolatedTestEnv, _LOCAL_OPENER

PERF_DIR = Path(__file__).resolve().parent


def api_req(method: str, path: str, token: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"http://localhost:3000{path}",
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with _LOCAL_OPENER.open(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    env = IsolatedTestEnv(with_frontend=False)
    try:
        env.start()
        host = env.create_test_user("chat_host")
        cand = env.create_test_user("chat_cand")
        h_jwt = env.mint_session_jwt(host["session_id"], expires_in_seconds=300)
        c_jwt = env.mint_session_jwt(cand["session_id"], expires_in_seconds=300)

        h_tok = api_req("GET", "/api/chat/token", h_jwt)
        c_tok = api_req("GET", "/api/chat/token", c_jwt)

        sess = api_req("POST", "/api/sessions", h_jwt, {"problem": "Two Sum", "difficulty": "easy"})
        sid = sess["session"]["_id"]
        call_id = sess["session"]["callId"]
        api_req("POST", f"/api/sessions/{sid}/join", c_jwt, {})

        proc_env = os.environ.copy()
        proc_env["STREAM_API_KEY"] = env.backend_env["STREAM_API_KEY"]
        proc_env["HOST_TOKEN"] = h_tok["token"]
        proc_env["CAND_TOKEN"] = c_tok["token"]
        proc_env["HOST_ID"] = h_tok["userId"]
        proc_env["CAND_ID"] = c_tok["userId"]
        proc_env["CHANNEL_ID"] = call_id

        proc = subprocess.run(["node", str(PERF_DIR / "stream_chat_bench.mjs")], env=proc_env)
        api_req("POST", f"/api/sessions/{sid}/end", h_jwt, {})
        if proc.returncode != 0:
            raise RuntimeError("stream_chat_bench.mjs failed")
    finally:
        env.stop()


if __name__ == "__main__":
    main()
