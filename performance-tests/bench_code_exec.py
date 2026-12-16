import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import IsolatedTestEnv, _LOCAL_OPENER

RESULTS_DIR = Path(__file__).resolve().parent / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

TEST_CASES = {
    "javascript": {
        "simple_success": 'console.log("Hello, HireCode!");',
        "arithmetic": "let s=0; for(let i=1;i<=10000;i++) s += i*i; console.log(s);",
        "array_string": 'const nums=[2,7,11,15]; const m=new Map(); for(let i=0;i<nums.length;i++){const d=9-nums[i]; if(m.has(d)){console.log([m.get(d),i]); break;} m.set(nums[i],i);} console.log("hirecode".split("").reverse().join(""));',
        "syntax_or_compile_error": "const x = ; console.log(x);",
        "runtime_error": "function f(){ throw new Error('Intentional runtime failure'); } f();",
        "large_input": "const arr = Array.from({length: 10000}, (_, i) => (i * 7) % 997); arr.sort((a,b)=>a-b); console.log(arr[0], arr[arr.length-1], arr.reduce((a,b)=>a+b,0));",
        "timeout_or_limit": "while(true) {}",
    },
    "python": {
        "simple_success": 'print("Hello, HireCode!")',
        "arithmetic": "print(sum(i*i for i in range(1, 10001)))",
        "array_string": 'nums=[2,7,11,15]\nm={}\nfor i,x in enumerate(nums):\n    if 9-x in m:\n        print([m[9-x],i]); break\n    m[x]=i\nprint("hirecode"[::-1])',
        "syntax_or_compile_error": "def broken(:\n    pass",
        "runtime_error": "print(1 // 0)",
        "large_input": "arr = [(i * 7) % 997 for i in range(10000)]\narr.sort()\nprint(arr[0], arr[-1], sum(arr))",
        "timeout_or_limit": "while True:\n    pass",
    },
    "java": {
        "simple_success": 'public class Solution { public static void main(String[] args) { System.out.println("Hello, HireCode!"); } }',
        "arithmetic": 'public class Solution { public static void main(String[] args) { long s=0; for(int i=1;i<=10000;i++) s += (long)i*i; System.out.println(s); } }',
        "array_string": 'import java.util.*;\npublic class Solution { public static void main(String[] args) { int[] nums={2,7,11,15}; Map<Integer,Integer> m=new HashMap<>(); for(int i=0;i<nums.length;i++){ if(m.containsKey(9-nums[i])){ System.out.println("["+m.get(9-nums[i])+", "+i+"]"); break; } m.put(nums[i],i); } System.out.println(new StringBuilder("hirecode").reverse().toString()); } }',
        "syntax_or_compile_error": 'public class Solution { public static void main(String[] args) { int x = ; } }',
        "runtime_error": 'public class Solution { public static void main(String[] args) { int x = 1 / 0; System.out.println(x); } }',
        "large_input": 'import java.util.*;\npublic class Solution { public static void main(String[] args) { int[] arr=new int[10000]; for(int i=0;i<arr.length;i++) arr[i]=(i*7)%997; Arrays.sort(arr); long sum=0; for(int v:arr) sum+=v; System.out.println(arr[0]+" "+arr[arr.length-1]+" "+sum); } }',
        "timeout_or_limit": 'public class Solution { public static void main(String[] args) { while(true) {} } }',
    },
}

WANDBOX_COMPILERS = {
    "javascript": "nodejs-20.17.0",
    "python": "cpython-3.12.7",
    "java": "openjdk-jdk-21+35",
}


def post_json(url: str, payload: dict, timeout: float = 25.0, local: bool = True) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "HireCode-CodeBench/1.0"},
    )
    opener = _LOCAL_OPENER if local else urllib.request.build_opener()
    t0 = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read()
            ms = (time.perf_counter() - t0) * 1000
            return {
                "http_status": resp.status,
                "latency_ms": round(ms, 2),
                "response_bytes": len(raw),
                "body": json.loads(raw.decode("utf-8", errors="replace")),
                "timed_out": False,
            }
    except urllib.error.HTTPError as e:
        raw = e.read()
        ms = (time.perf_counter() - t0) * 1000
        try:
            body = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            body = {"raw": raw.decode("utf-8", errors="replace")}
        return {
            "http_status": e.code,
            "latency_ms": round(ms, 2),
            "response_bytes": len(raw),
            "body": body,
            "timed_out": e.code in (502, 503, 504),
        }
    except Exception as e:
        ms = (time.perf_counter() - t0) * 1000
        return {
            "http_status": 0,
            "latency_ms": round(ms, 2),
            "response_bytes": 0,
            "body": {"error": str(e)},
            "timed_out": True,
        }


def summarize_latencies(vals: list[float]) -> dict:
    if not vals:
        return {}
    s = sorted(vals)
    p95_idx = min(len(s) - 1, int(0.95 * (len(s) - 1)))
    return {
        "count": len(s),
        "avg_ms": round(statistics.mean(s), 2),
        "min_ms": round(s[0], 2),
        "p50_ms": round(statistics.median(s), 2),
        "p95_ms": round(s[p95_idx], 2),
        "max_ms": round(s[-1], 2),
    }


def main():
    env = IsolatedTestEnv(with_frontend=False)
    report = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "languages": {}, "wandbox_vs_backend": {}, "validation_overhead": {}}

    try:
        env.start()

        # 1. Measure pure HireCode backend validation/Express overhead (no external Wandbox call)
        val_latencies = []
        for _ in range(10):
            r = post_json("http://localhost:3000/api/code/execute", {"language": "ruby", "code": "puts 1"}, timeout=10.0, local=True)
            val_latencies.append(r["latency_ms"])
        report["validation_overhead"] = summarize_latencies(val_latencies)
        print("Validation-only overhead (400):", report["validation_overhead"], flush=True)

        # 2. Run all 7 scenarios per language
        for lang, cases in TEST_CASES.items():
            report["languages"][lang] = {}
            for case_name, code in cases.items():
                iters = 1 if case_name == "timeout_or_limit" else 3
                runs = []
                for idx in range(iters):
                    res = post_json(
                        "http://localhost:3000/api/code/execute",
                        {"language": lang, "code": code},
                        timeout=25.0,
                        local=True,
                    )
                    body = res["body"] if isinstance(res["body"], dict) else {}
                    runs.append({
                        "iteration": idx + 1,
                        "http_status": res["http_status"],
                        "latency_ms": res["latency_ms"],
                        "response_bytes": res["response_bytes"],
                        "success_flag": body.get("success"),
                        "timed_out": res["timed_out"] or ("abort" in str(body.get("error", "")).lower()),
                        "output_preview": str(body.get("output", ""))[:120],
                        "error_preview": str(body.get("error", ""))[:160],
                    })
                    print(
                        f"[{lang}/{case_name} #{idx+1}] status={res['http_status']} success={body.get('success')} "
                        f"ms={res['latency_ms']} bytes={res['response_bytes']}",
                        flush=True,
                    )
                    time.sleep(0.5)

                lat_list = [r["latency_ms"] for r in runs]
                size_list = [r["response_bytes"] for r in runs]
                report["languages"][lang][case_name] = {
                    "runs": runs,
                    "latency_summary": summarize_latencies(lat_list),
                    "avg_response_bytes": round(statistics.mean(size_list), 1),
                    "success_rate_pct": round(100.0 * sum(1 for r in runs if r["success_flag"] is True) / len(runs), 1),
                    "failure_rate_pct": round(100.0 * sum(1 for r in runs if r["success_flag"] is not True) / len(runs), 1),
                    "timeout_rate_pct": round(100.0 * sum(1 for r in runs if r["timed_out"]) / len(runs), 1),
                }

        # 3. Direct Wandbox vs HireCode Backend paired latency comparison (3 iterations each)
        for lang in ("javascript", "python", "java"):
            code = TEST_CASES[lang]["simple_success"]
            if lang == "java":
                wandbox_code = code.replace("public class ", "class ")
            else:
                wandbox_code = code
            direct_ms = []
            backend_ms = []
            for _ in range(3):
                d_res = post_json(
                    "https://wandbox.org/api/compile.json",
                    {"compiler": WANDBOX_COMPILERS[lang], "code": wandbox_code},
                    timeout=20.0,
                    local=False,
                )
                direct_ms.append(d_res["latency_ms"])
                time.sleep(0.4)
                b_res = post_json(
                    "http://localhost:3000/api/code/execute",
                    {"language": lang, "code": code},
                    timeout=20.0,
                    local=True,
                )
                backend_ms.append(b_res["latency_ms"])
                time.sleep(0.4)

            d_med = statistics.median(direct_ms)
            b_med = statistics.median(backend_ms)
            report["wandbox_vs_backend"][lang] = {
                "direct_wandbox_ms": direct_ms,
                "hirecode_backend_ms": backend_ms,
                "direct_median_ms": round(d_med, 2),
                "backend_median_ms": round(b_med, 2),
                "estimated_overhead_ms": round(b_med - d_med, 2),
            }
            print(f"[Wandbox vs Backend {lang}] direct_med={d_med:.1f}ms, backend_med={b_med:.1f}ms", flush=True)

        out_path = RESULTS_DIR / "code_execution_benchmark.json"
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("Saved code execution benchmark ->", out_path, flush=True)
    finally:
        env.stop()


if __name__ == "__main__":
    main()
