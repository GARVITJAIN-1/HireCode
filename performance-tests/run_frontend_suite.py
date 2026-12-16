import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import IsolatedTestEnv

PERF_DIR = Path(__file__).resolve().parent


def main():
    env = IsolatedTestEnv(with_frontend=True)
    try:
        env.start()
        host = env.create_test_user("ui_host")
        cand = env.create_test_user("ui_cand")
        host_ticket = env.mint_sign_in_ticket(host["user_id"], expires_in_seconds=600)
        cand_ticket = env.mint_sign_in_ticket(cand["user_id"], expires_in_seconds=600)
        lh_ticket = env.mint_sign_in_ticket(host["user_id"], expires_in_seconds=600)

        proc_env = os.environ.copy()
        proc_env["BASE_FRONTEND_URL"] = "http://localhost:5173"
        proc_env["HOST_TICKET"] = host_ticket
        proc_env["CAND_TICKET"] = cand_ticket
        proc_env["LH_TICKET"] = lh_ticket

        proc = subprocess.run(
            ["node", str(PERF_DIR / "playwright_lighthouse.mjs")],
            cwd=str(PERF_DIR.parent),
            env=proc_env,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"playwright_lighthouse.mjs exited with {proc.returncode}")
    finally:
        env.stop()


if __name__ == "__main__":
    main()
