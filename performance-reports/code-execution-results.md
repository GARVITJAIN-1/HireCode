# HireCode – Code Execution Performance Results

**Endpoint Tested:** `POST /api/code/execute` (`backend/src/controllers/code.controller.js`)  
**Implementation Verified:** Sends `{ compiler, code }` to `https://wandbox.org/api/compile.json` (`15,000 ms` `AbortController` timeout). For JavaScript (`javascript`/`js`/`node`) only, falls back to local `node:vm` sandbox (`4,000 ms` timeout) whenever Wandbox throws, times out, or returns a non-OK HTTP status. Python and Java have no local fallback.

---

## 1. Per-Language Scenario Results

Each test case ran 3 iterations (except `timeout_or_limit`, run once per language) against `http://localhost:3000/api/code/execute`.

### 1.1 JavaScript (`COMPILER_MAP`: `nodejs-20.17.0` + local `node:vm` fallback)

| Test Case | HTTP Statuses | Avg (ms) | p50 (ms) | Max (ms) | Avg Resp Size | Program Success Rate | HTTP 200 Delivery | Notes |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `simple_success` | 3x `200` | 6,336.82 | 2,467.61 | 15,035.69 | 140 B | 100.0% | 100.0% | Run #1 hit 15s Wandbox timeout → fell back to `node:vm`; #2/#3 succeeded on Wandbox |
| `arithmetic` | 3x `200` | 2,567.66 | 1,875.43 | 4,105.33 | 128 B | 100.0% | 100.0% | All 3 executed via Wandbox (`333383335000`) |
| `array_string` | 3x `200` | 1,786.44 | 1,660.37 | 2,149.39 | 146 B | 100.0% | 100.0% | All 3 executed via Wandbox |
| `syntax_or_compile_error` | 3x `200` | 871.81 | 256.06 | 2,157.85 | 724 B | 0.0% (expected error) | 100.0% | #1 via Wandbox (`2,157.85 ms`); #2/#3 hit Wandbox non-OK and caught `SyntaxError` in `node:vm` (`201–256 ms`) |
| `runtime_error` | 3x `200` | 240.73 | 218.32 | 303.30 | 174 B | 0.0% (expected error) | 100.0% | Wandbox returned non-OK quickly → `node:vm` caught `Intentional runtime failure` |
| `large_input` (10k sort/sum) | 3x `200` | 314.24 | 239.39 | 471.06 | 131 B | 100.0% | 100.0% | Executed cleanly via `node:vm` fallback after Wandbox non-OK |
| `timeout_or_limit` (`while(true){}`) | 1x `200` | 4,225.94 | 4,225.94 | 4,225.94 | 210 B | 0.0% (expected timeout) | 100.0% | Wandbox non-OK (~200 ms) + `node:vm` 4,000 ms timeout (`Script execution timed out after 4000ms`) |

### 1.2 Python (`COMPILER_MAP`: `cpython-3.12.7`, no local fallback)

| Test Case | HTTP Statuses | Avg (ms) | p50 (ms) | Max (ms) | Avg Resp Size | Program Success Rate | Notes |
|---|---|---:|---:|---:|---:|---:|---|
| `simple_success` | 3x `502` | 222.90 | 221.33 | 240.60 | 91 B | 0.0% | Upstream Wandbox HTTP 500 `Error: Unknown compiler` |
| `arithmetic` | 3x `502` | 220.48 | 210.76 | 247.88 | 91 B | 0.0% | Upstream Wandbox HTTP 500 `Error: Unknown compiler` |
| `array_string` | 3x `502` | 200.65 | 196.98 | 213.15 | 91 B | 0.0% | Upstream Wandbox HTTP 500 `Error: Unknown compiler` |
| `syntax_or_compile_error` | 3x `502` | 274.58 | 210.08 | 421.36 | 91 B | 0.0% | Upstream Wandbox HTTP 500 `Error: Unknown compiler` |
| `runtime_error` | 3x `502` | 209.11 | 210.29 | 219.61 | 91 B | 0.0% | Upstream Wandbox HTTP 500 `Error: Unknown compiler` |
| `large_input` | 3x `502` | 209.05 | 214.87 | 221.11 | 91 B | 0.0% | Upstream Wandbox HTTP 500 `Error: Unknown compiler` |
| `timeout_or_limit` | 1x `502` | 198.39 | 198.39 | 198.39 | 91 B | 0.0% | Upstream Wandbox HTTP 500 `Error: Unknown compiler` |

**Root Cause Verified:** Querying `https://wandbox.org/api/list.json` confirms Wandbox currently provides `cpython-3.12.16` (and `3.13.18`–`3.15.2`), **not** `cpython-3.12.7`. Because `code.controller.js` hardcodes `cpython-3.12.7` and has no local Python fallback, 100% of Python submissions fail with HTTP `502` (`"Remote compilation service returned an error. Please try again."`).

### 1.3 Java (`COMPILER_MAP`: `openjdk-jdk-21+35`, no local fallback)

| Test Case | HTTP Statuses | Avg (ms) | p50 (ms) | Max (ms) | Avg Resp Size | Program Success Rate | Notes |
|---|---|---:|---:|---:|---:|---:|---|
| `simple_success` | 3x `502` | 426.23 | 199.78 | 884.97 | 91 B | 0.0% | Wandbox returned non-OK (`429 Too many requests` under burst) |
| `arithmetic` | 3x `502` | 219.19 | 209.23 | 247.87 | 91 B | 0.0% | Wandbox rate-limited (`502`) |
| `array_string` | 3x `502` | 233.87 | 215.81 | 290.84 | 91 B | 0.0% | Wandbox rate-limited (`502`) |
| `syntax_or_compile_error` | 3x `502` | 360.17 | 374.12 | 504.81 | 91 B | 0.0% | Wandbox rate-limited (`502`) |
| `runtime_error` | 2x `502`, 1x `200` | 4,541.39 | 968.29 | 12,426.08 | 193.7 B | 0.0% (1/3 caught `ArithmeticException` via Wandbox) | Run #3 succeeded on Wandbox (`12,426.08 ms`), returning `ArithmeticException: / by zero` |
| `large_input` (10k sort/sum) | 3x `200` | 4,354.38 | 4,299.95 | 5,440.02 | 131 B | 100.0% | All 3 compiled & ran via Wandbox (`0 996 4968105`) |
| `timeout_or_limit` (`while(true){}`) | 1x `503` | 15,011.37 | 15,011.37 | 15,011.37 | 189 B | 0.0% (aborted) | Backend `AbortController` aborted at `15,000 ms` → HTTP `503` |

---

## 2. Backend Overhead vs. External Wandbox Latency

To separate HireCode backend latency from external Wandbox latency:

1. **Pure Backend Validation / Express Overhead** (10 requests with unsupported language `"ruby"` returning HTTP `400` without calling Wandbox):
   - **Avg:** `26.65 ms` | **p50:** `29.25 ms` | **p95:** `31.20 ms` | **Min:** `3.86 ms` | **Max:** `84.41 ms`.
2. **Direct Wandbox Probe (`performance-tests/wandbox_direct_probe.mjs`, 1.5s spacing via Node `fetch`)**:
   - `nodejs-20.17.0` (`"Hello, HireCode!"`): `1,987 ms`, `1,151 ms`, `1,221 ms` (all HTTP `200`, median **`1,221 ms`**).
   - `cpython-3.12.7` (configured in HireCode): `283 ms`, `206 ms`, `207 ms` (all HTTP `500 Error: Unknown compiler`).
   - `cpython-3.12.16` (available on Wandbox, tested directly for comparison): `2,574 ms`, `1,632 ms`, `2,116 ms` (all HTTP `200`, median **`2,116 ms`**).
   - `openjdk-jdk-21+35`: `198 ms`, `186 ms`, `202 ms` (all HTTP `429 Error: Too many requests` due to prior benchmark volume).

### Summary Takeaway
- **Over 97% of end-to-end execution latency (`1.5s – 15.0s`) is external Wandbox network + container compilation/execution time**, whereas HireCode's local Express handling overhead is ~`4–31 ms`.
- **Resilience Gap:** JavaScript benefits from `runJsLocally` (`node:vm` fallback), achieving `100%` HTTP `200` execution availability even when Wandbox rate-limits or times out (though a Wandbox timeout forces a `15,000 ms` wait before local fallback runs). Python (`cpython-3.12.7`) is currently broken against live Wandbox (`0%` success), and Java is vulnerable to Wandbox `429` rate limits and `15s` timeouts (`502`/`503`).
