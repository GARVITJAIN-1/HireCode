import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
PERF_DIR = ROOT_DIR / "performance-tests"
MONGO_DIR = PERF_DIR / ".tmp-mongo"
MONGO_PORT = 27019
MONGOD_EXE = Path(r"C:\Program Files\MongoDB\Server\8.0\bin\mongod.exe")


def load_env_file(path: Path) -> dict:
    env = {}
    if not path.exists():
        return env
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def wait_for_port(host: str, port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return True
        except OSError:
            time.sleep(0.25)
    return False


_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def wait_for_http(url: str, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            with _LOCAL_OPENER.open(url, timeout=5.0) as resp:
                if resp.status < 500:
                    return True
        except Exception as e:
            last_err = e
            time.sleep(0.3)
    print(f"wait_for_http({url}) failed: {last_err}", file=sys.stderr)
    return False


def clerk_request(secret_key: str, method: str, path: str, payload: dict | None = None) -> dict:
    url = f"https://api.clerk.com/v1{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/json",
            "User-Agent": "HireCode-Perf-Harness/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Clerk API {method} {path} -> HTTP {e.code}: {err_body}")


class IsolatedTestEnv:
    def __init__(self, with_frontend: bool = False):
        self.backend_env = load_env_file(ROOT_DIR / "backend" / ".env")
        self.frontend_env = load_env_file(ROOT_DIR / "frontend" / ".env")
        self.with_frontend = with_frontend
        self.mongod_proc = None
        self.backend_proc = None
        self.frontend_proc = None
        self.created_user_ids: list[str] = []
        self.session_ids: list[str] = []
        self.log_dir = PERF_DIR / "logs"
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def start(self):
        if MONGO_DIR.exists():
            shutil.rmtree(MONGO_DIR, ignore_errors=True)
        MONGO_DIR.mkdir(parents=True, exist_ok=True)

        mongo_log = open(self.log_dir / "mongod.log", "w", encoding="utf-8")
        self.mongod_proc = subprocess.Popen(
            [
                str(MONGOD_EXE),
                "--port",
                str(MONGO_PORT),
                "--dbpath",
                str(MONGO_DIR),
                "--bind_ip",
                "127.0.0.1",
            ],
            stdout=mongo_log,
            stderr=subprocess.STDOUT,
        )
        if not wait_for_port("127.0.0.1", MONGO_PORT, timeout=25):
            raise RuntimeError("Local mongod failed to start on port 27019")

        env = os.environ.copy()
        env.update(self.backend_env)
        env["DB_URL"] = f"mongodb://127.0.0.1:{MONGO_PORT}/hirecode_perf_test"
        env["PORT"] = "3000"
        env["NODE_ENV"] = "development"
        env["CLIENT_URL"] = "http://localhost:5173"

        backend_log = open(self.log_dir / "backend.log", "w", encoding="utf-8")
        self.backend_proc = subprocess.Popen(
            ["node", "src/server.js"],
            cwd=str(ROOT_DIR / "backend"),
            env=env,
            stdout=backend_log,
            stderr=subprocess.STDOUT,
        )
        if not wait_for_http("http://localhost:3000/api/health", timeout=30):
            raise RuntimeError("Backend server failed to start on port 3000")

        if self.with_frontend:
            dist_dir = PERF_DIR / ".tmp-dist"
            if not dist_dir.exists():
                raise RuntimeError("Frontend dist not built yet at performance-tests/.tmp-dist")
            fe_log = open(self.log_dir / "frontend.log", "w", encoding="utf-8")
            self.frontend_proc = subprocess.Popen(
                ["node", str(PERF_DIR / "static-spa-server.mjs"), str(dist_dir), "5173"],
                cwd=str(PERF_DIR),
                stdout=fe_log,
                stderr=subprocess.STDOUT,
            )
            if not wait_for_http("http://localhost:5173/", timeout=15):
                raise RuntimeError("Static SPA frontend failed to start on port 5173")

    def create_test_user(self, label: str) -> dict:
        secret = self.backend_env["CLERK_SECRET_KEY"]
        ts = int(time.time() * 1000)
        username = f"perf_{label}_{ts}"
        email = f"{username}@example.com"
        user = clerk_request(
            secret,
            "POST",
            "/users",
            {
                "first_name": "Perf",
                "last_name": label.capitalize(),
                "username": username,
                "email_address": [email],
                "skip_password_requirement": True,
                "skip_password_checks": True,
            },
        )
        user_id = user["id"]
        self.created_user_ids.append(user_id)
        sess = clerk_request(secret, "POST", "/sessions", {"user_id": user_id})
        self.session_ids.append(sess["id"])
        return {"user_id": user_id, "session_id": sess["id"], "email": email, "username": username}

    def mint_session_jwt(self, session_id: str, expires_in_seconds: int = 300) -> str:
        secret = self.backend_env["CLERK_SECRET_KEY"]
        resp = clerk_request(
            secret,
            "POST",
            f"/sessions/{session_id}/tokens",
            {"expires_in_seconds": expires_in_seconds},
        )
        return resp["jwt"]

    def mint_sign_in_ticket(self, user_id: str, expires_in_seconds: int = 600) -> str:
        secret = self.backend_env["CLERK_SECRET_KEY"]
        resp = clerk_request(
            secret,
            "POST",
            "/sign_in_tokens",
            {"user_id": user_id, "expires_in_seconds": expires_in_seconds},
        )
        return resp["token"]

    def cleanup_users(self):
        secret = self.backend_env.get("CLERK_SECRET_KEY")
        if not secret:
            return
        for sid in self.session_ids:
            try:
                clerk_request(secret, "POST", f"/sessions/{sid}/revoke", {})
            except Exception:
                pass
        for uid in self.created_user_ids:
            try:
                clerk_request(secret, "DELETE", f"/users/{uid}")
            except Exception:
                pass
        self.session_ids.clear()
        self.created_user_ids.clear()

    def stop(self):
        self.cleanup_users()
        for proc in (self.frontend_proc, self.backend_proc, self.mongod_proc):
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        if MONGO_DIR.exists():
            shutil.rmtree(MONGO_DIR, ignore_errors=True)


if __name__ == "__main__":
    if "--check" in sys.argv:
        env = IsolatedTestEnv(with_frontend=False)
        try:
            env.start()
            u1 = env.create_test_user("host")
            jwt1 = env.mint_session_jwt(u1["session_id"], expires_in_seconds=120)
            req = urllib.request.Request(
                "http://localhost:3000/api/sessions/active",
                headers={"Authorization": f"Bearer {jwt1}"},
            )
            with _LOCAL_OPENER.open(req, timeout=15) as r:
                print("Authenticated /api/sessions/active status:", r.status, "body:", r.read().decode())
        finally:
            env.stop()
