# HireCode – API Performance Results (Grafana k6)

**Test Tool:** Grafana k6 `v2.4.0` (`windows/amd64`)  
**Target Environment:** Local Express v5 backend (`http://localhost:3000`) connected to isolated local MongoDB `8.0.11` (`127.0.0.1:27019/hirecode_perf_test`), Clerk `pk_test_`/`sk_test_` JWT authentication, and Stream Video/Chat APIs.  
**Proposed Thresholds (Benchmarks, Not Claims):** `http_req_duration p(95) < 500 ms` and `app_error_rate < 1%` for read/auth load; `lifecycle_error_rate < 5%` for Stream-backed write lifecycle.

---

## 1. Read & Auth API Load Scenarios (1, 5, 10, 25 VUs)

Each iteration executed 6 requests in sequence (`sleep(0.2)` between iterations):
1. `GET /api/health` (public health endpoint)
2. `GET /api/sessions/active` (authenticated; seeded with 5 active sessions)
3. `GET /api/sessions/my-recent` (authenticated; seeded with 3 completed sessions)
4. `GET /api/sessions/:id` (authenticated; single populated session lookup)
5. `GET /api/chat/token` (authenticated; Stream Chat JWT minting)
6. `GET /api/sessions/active` (unauthenticated with `redirects: 0`; verifies `302` Clerk auth redirect)

### 1.1 Scenario-Level Throughput, Error Rate, and Resource Consumption

| Scenario | VUs | Ramp / Steady / Down | Total Requests | Throughput (RPS) | App Error Rate | Failed Reqs | Proposed Threshold | Avg / Max Backend CPU | Avg / Max Backend RSS |
|---|---:|---|---:|---:|---:|---:|---|---:|---:|
| Baseline | 1 | 5s / 20s / 5s | 762 | 25.37 | 0.00% | 0 | Passed | 11.75% / 18.20% | 100.18 MB / 115.36 MB |
| Light load | 5 | 5s / 25s / 5s | 3,780 | 107.80 | 0.00% | 0 | Passed | 30.54% / 47.70% | 120.53 MB / 123.77 MB |
| Moderate load | 10 | 10s / 25s / 5s | 8,112 | 202.30 | 0.00% | 0 | Passed | 39.10% / 59.40% | 126.09 MB / 135.45 MB |
| Higher load | 25 | 15s / 30s / 10s | 20,352 | 369.62 | 0.00% | 0 | Passed | 74.89% / 112.50% | 177.56 MB / 229.53 MB |

**Total Read/Auth Requests Executed:** `33,006` with `0` application failures (`0.00%` error rate).

### 1.2 Overall HTTP Request Duration Across Scenarios (ms)

| Scenario | Min (ms) | Avg (ms) | p50 / Med (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline (1 VU) | 0.00 | 5.63 | 4.99 | 10.40 | 11.93 | 17.77 | 42.12 |
| Light (5 VUs) | 0.00 | 6.57 | 5.07 | 11.78 | 15.48 | 31.37 | 260.90 |
| Moderate (10 VUs) | 0.00 | 6.86 | 5.39 | 14.33 | 18.81 | 26.49 | 51.63 |
| Higher (25 VUs) | 0.00 | 18.99 | 7.09 | 58.46 | 71.12 | 98.79 | 214.09 |

### 1.3 HTTP Status Code Distribution (Read/Auth Suite)

| Scenario | HTTP 200 | HTTP 302 (Unauth Rejected) | 4xx/5xx Unexpected |
|---|---:|---:|---:|
| Baseline (1 VU) | 635 | 127 | 0 |
| Light (5 VUs) | 3,150 | 630 | 0 |
| Moderate (10 VUs) | 6,760 | 1,352 | 0 |
| Higher (25 VUs) | 16,960 | 3,392 | 0 |

---

## 2. Endpoint-Wise Latency Breakdown (Read & Auth Endpoints)

### 2.1 `GET /api/health`
| VUs | Avg (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 3.11 | 2.27 | 4.91 | 5.97 | 8.68 | 42.12 |
| 5 | 3.90 | 2.01 | 5.52 | 8.37 | 32.99 | 229.16 |
| 10 | 3.05 | 2.09 | 6.02 | 8.35 | 14.68 | 33.40 |
| 25 | 8.76 | 2.91 | 24.35 | 28.90 | 40.61 | 102.20 |

### 2.2 `GET /api/sessions/active` (Authenticated)
| VUs | Avg (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 10.42 | 9.55 | 13.61 | 15.40 | 29.68 | 35.11 |
| 5 | 10.50 | 8.21 | 15.52 | 19.97 | 55.52 | 260.90 |
| 10 | 11.04 | 9.10 | 20.02 | 23.82 | 33.85 | 49.81 |
| 25 | 28.04 | 10.27 | 74.02 | 87.82 | 117.83 | 186.58 |

### 2.3 `GET /api/sessions/my-recent` (Authenticated)
| VUs | Avg (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 6.60 | 6.06 | 8.80 | 10.23 | 13.23 | 36.93 |
| 5 | 8.42 | 6.29 | 13.04 | 18.67 | 45.77 | 229.62 |
| 10 | 8.61 | 6.90 | 16.45 | 20.25 | 26.18 | 51.33 |
| 25 | 22.94 | 8.13 | 61.17 | 71.24 | 95.34 | 190.25 |

### 2.4 `GET /api/sessions/:id` (Authenticated)
| VUs | Avg (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 7.28 | 6.57 | 10.45 | 11.19 | 16.63 | 40.68 |
| 5 | 8.31 | 7.00 | 13.87 | 17.21 | 27.53 | 53.77 |
| 10 | 9.51 | 7.94 | 17.85 | 21.27 | 27.56 | 51.63 |
| 25 | 27.33 | 9.52 | 72.34 | 84.02 | 117.27 | 214.09 |

### 2.5 `GET /api/chat/token` (Authenticated)
| VUs | Avg (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 4.90 | 4.52 | 7.15 | 8.29 | 12.03 | 19.08 |
| 5 | 5.83 | 4.89 | 9.82 | 12.01 | 23.72 | 31.74 |
| 10 | 6.32 | 5.21 | 11.18 | 14.08 | 22.21 | 43.36 |
| 25 | 18.50 | 6.88 | 48.90 | 56.29 | 81.48 | 162.52 |

### 2.6 `GET /api/sessions/active` (Unauthenticated Auth-Protection Check)
| VUs | Avg (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1.48 | 1.24 | 2.63 | 3.52 | 6.00 | 6.51 |
| 5 | 2.46 | 1.64 | 4.43 | 6.02 | 9.90 | 139.80 |
| 10 | 2.60 | 1.95 | 5.47 | 7.30 | 11.51 | 24.82 |
| 25 | 8.36 | 2.99 | 22.86 | 26.80 | 36.49 | 98.41 |

---

## 3. Controlled Session Write-Lifecycle Load Tests (Stream-Backed)

Because `POST /api/sessions`, `POST /api/sessions/:id/join`, and `POST /api/sessions/:id/end` execute synchronous external calls against Stream Video and Stream Chat APIs, they were tested in controlled `shared-iterations` runs (`5` full create→join→end lifecycles at 1 VU; `10` lifecycles at 5 VUs) to avoid overloading Stream quotas.

| Scenario | VUs | Total Requests | Throughput (RPS) | App Error Rate | Status Codes | Avg / Max Backend CPU |
|---|---:|---:|---:|---:|---|---:|
| `write_vu1_baseline` | 1 | 15 (5x3) | 1.42 | 0.00% | 10x `200`, 5x `201` | 1.85% / 4.70% |
| `write_vu5_light` | 5 | 30 (10x3) | 5.64 | 0.00% | 20x `200`, 10x `201` | 7.02% / 17.20% |

### Write Endpoint Latency Breakdown (ms)

| Endpoint | Scenario | Avg (ms) | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| `POST /api/sessions` | 1 VU | 934.16 | 912.22 | 1,039.80 | 1,076.23 | 1,105.37 | 1,112.65 |
| `POST /api/sessions` | 5 VUs | 980.25 | 987.28 | 1,127.63 | 1,135.28 | 1,141.40 | 1,142.93 |
| `POST /api/sessions/:id/join` | 1 VU | 502.09 | 459.14 | 588.73 | 598.90 | 607.04 | 609.07 |
| `POST /api/sessions/:id/join` | 5 VUs | 546.41 | 542.50 | 586.39 | 590.83 | 594.38 | 595.27 |
| `POST /api/sessions/:id/end` | 1 VU | 359.68 | 350.07 | 378.38 | 378.56 | 378.71 | 378.75 |
| `POST /api/sessions/:id/end` | 5 VUs | 457.31 | 369.89 | 511.02 | 851.84 | 1,124.49 | 1,192.65 |

### Key Observations
- **Read/Auth Scaling**: Between 1 and 10 VUs, p95 latency stays under `19 ms` (`11.93 ms` → `18.81 ms`) while throughput scales nearly linearly (`25.37` → `202.30 RPS`). At 25 VUs (`369.62 RPS`), single-process Node.js CPU reaches `74.89%` avg (`112.50%` peak) and tail latency rises (`p95: 71.12 ms`, `p99: 98.79 ms`).
- **Write-Path I/O Bottleneck**: Write endpoints spend `350–1,193 ms` waiting on sequential external Stream API calls (`call.getOrCreate` + `channel.create`, `channel.addMembers`, `call.end()`), while backend CPU remains low (`1.85%–7.02%` avg).
- **First-Request User Sync Cost** (observed in smoke tests, not repeated once user exists in MongoDB): The first authenticated API call for a new Clerk user triggers `clerkClient.users.getUser()` + `User.create()` + `upsertStreamUser()`, taking `1,148–1,213 ms` vs `8–28 ms` on subsequent cached MongoDB lookups.
