# HireCode – Performance Evaluation Summary

**Evaluation Type:** Measurement-Only Baseline Performance Testing & QA Automation  
**Repository State:** Branch `main` @ `662effcfe7a768800200fb6d167835064e4c1189` (`0` modifications to existing app source, configs, dependencies, or `.env`)

---

## 1. Testing Environment & Tools

- **Host Machine:** Intel(R) Core(TM) Ultra 5 125H (18 logical cores), 15.4 GB RAM, Windows 11 (`Windows_NT 10.0.26300`), Node.js `v22.13.0`, Python `3.11`.
- **Isolated Test Infrastructure:**
  - Local `mongod` `8.0.11` on `127.0.0.1:27019` (`hirecode_perf_test` disposable database; production Atlas `interview_db` untouched).
  - HireCode Express v5 backend on `http://localhost:3000`.
  - Production frontend Vite `8.0.16` build (`performance-tests/.tmp-dist`) served on `http://localhost:5173`.
  - Disposable Clerk test accounts (`pk_test_`/`sk_test_`) created and deleted per suite run.
- **Tools Used:**
  - **Grafana k6 `v2.4.0`** (HTTP API load & concurrency benchmarks)
  - **Google Lighthouse `12.8.2`** (3 desktop runs per route across 5 routes = 15 audits)
  - **Playwright `1.66.0` + Chrome** (UI functional smoke, navigation timings, two-browser WebRTC/Chat check)
  - **Stream Chat Node SDK `9.47.0`** (two-account real-time WebSocket chat delivery benchmark)
  - **Python `psutil` & `urllib` / Node `fetch`** (process CPU/RAM monitoring, API smoke tests, Wandbox execution benchmarks)

---

## 2. Key Measured Metrics Overview

| Area | Key Measured Results |
|---|---|
| **API Read & Auth Load (k6, 1–25 VUs)** | `33,006` total requests across 4 stages (`25.37` → `107.80` → `202.30` → `369.62 RPS`), **`0.00%` app error rate**; overall median latency **`4.99–7.09 ms`**, p95 **`11.93 ms` (1 VU)**, **`18.81 ms` (10 VUs)**, **`71.12 ms` (25 VUs)** |
| **Session Write Lifecycle (k6, Stream-backed)** | `0.00%` error rate (`45` requests across 1 & 5 VUs); `POST /api/sessions` avg **`934–980 ms`** (`p95: 1,076–1,135 ms`), `POST /join` avg **`502–546 ms`**, `POST /end` avg **`360–457 ms`** |
| **Code Execution (`POST /api/code/execute`)** | Express validation overhead **`26.65 ms` avg** (`p50: 29.25 ms`); **JavaScript** `100%` HTTP 200 delivery (`240.73–6,336.82 ms` avg across scenarios via Wandbox + `node:vm` fallback); **Java** `4/19` HTTP 200 (`3,323–12,426 ms`), `14/19` HTTP 502 (Wandbox `429`), `1/19` HTTP 503 (`15,011 ms` timeout); **Python** `0%` (`19/19` HTTP 502 due to missing `cpython-3.12.7` on Wandbox) |
| **Frontend Bundle & Lighthouse (3 runs/route)** | Main JS bundle **`2,745.55 kB`** (`767.37 kB` gzip) + CSS **`570.55 kB`** (`81.96 kB` gzip). Median Lighthouse Perf Scores: `/` **`46`** (cold FCP `17,729 ms`, LCP `20,304 ms`), `/dashboard` **`68`** (warm FCP `797 ms`, LCP `1,810 ms`), `/problems` **`65`**, `/problem/two-sum` **`55`** (TBT `1,645 ms`), `/session/:id` **`52`** (TBT `5,087 ms`); CLS **`0.0018–0.0117`** across all routes |
| **Stream Video & Chat Integration** | Video & Chat initialized for both Host (`4,083 ms`) & Candidate (`10,099 ms`). Stream Chat SDK 2-account delivery latency: **`510.8 ms` avg / `534 ms` median** (`437–592 ms`, `10/10` delivered). **UI bug discovered:** `useSessionById` 5s polling triggers `useStreamClient` disconnect/crash in live UI |
| **Functional Smoke Tests** | Pre/post-load API smoke: `11/11` core platform checks passed both before & after load (`0` load regressions); UI smoke: `14/15` steps passed (Host `End Session` blocked by the 5s Stream disconnect React crash) |

---

## 3. Important Findings Summary

1. **High-performing read API layer (`~5–7 ms` median, `369.62 RPS` at 25 VUs with `0%` errors)**, bottlenecked primarily by single-core JWT verification CPU (`112.5%` peak at 25 VUs) rather than MongoDB.
2. **External I/O dominates write & code execution latency**: Stream API calls add `360–1,135 ms` to session lifecycle routes; Wandbox adds `1.2–15.0 s` to code execution and enforces strict rate limits (`429`), while `cpython-3.12.7` is broken upstream (`500 Unknown compiler`).
3. **Unoptimized `2.75 MB` unsplit frontend bundle** causes cold-load Lighthouse FCP/LCP delays (`17.7 s` / `20.3 s` on `/`), though warm-cache authenticated navigation achieves `~800 ms` FCP and near-zero CLS (`< 0.012`).
4. **Two real client-side React hook bugs in `SessionPage.jsx` / `useStreamClient.js`**: 5-second `useSessionById` polling causes `client.disconnect()` crashes on active chat channels, and `joinSessionMutation` in a `useEffect` dependency array creates a `409 Conflict` request loop.

---

## 4. Testing Limitations

- **External Third-Party Dependencies:** Code execution (`wandbox.org`), Clerk (`pk_test_`), and Stream (`streamClient` / `chatClient`) are live third-party SaaS services; high-concurrency load testing was intentionally restricted on Stream-backed write endpoints (`<= 5 VUs`) and Wandbox (`3` sequential runs/case) to prevent quota exhaustion and rate-limit bans.
- **Headless WebRTC Media:** Playwright used Chromium fake media devices (`--use-fake-device-for-media-stream`); real hardware camera/microphone encoding bitrate, packet loss, and TURN/STUN NAT traversal over WAN were not measured.
- **Inngest Webhooks (`/api/inngest`):** Clerk webhook signatures (`clerk/user.created`, `clerk/user.deleted`) were not replayed against an Inngest Cloud/Dev server; user auto-sync was exercised via `protectRoute.js` instead.
- **Simulated vs. Live Network Throttling:** Lighthouse desktop throttling was simulated against `localhost:5173` serving uncompressed static assets (matching `express.static` in `backend/src/server.js`).
- **Database Scale:** Tests ran against a clean isolated local MongoDB (`8` seeded sessions), not a multi-gigabyte production dataset.
