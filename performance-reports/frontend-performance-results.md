# HireCode – Frontend Performance Results (Lighthouse, Playwright & Bundle Analysis)

**Tools Used:** Google Lighthouse `12.8.2` (desktop preset, 3 runs per route), Playwright `1.66.0` (Chrome headless), Vite `8.0.16` production build inspection.  
**Target Served:** Exact production build of `HEAD` (`performance-tests/.tmp-dist`) served locally on `http://localhost:5173` via `static-spa-server.mjs` (matching `backend/src/server.js`'s `express.static` behavior with no gzip middleware).  
**Authentication for Protected Routes:** Persistent Chrome profile authenticated via disposable Clerk test user ticket (`LH_TICKET`), with Lighthouse `disableStorageReset: true` on `/dashboard`, `/problems`, `/problem/two-sum`, and `/session/:id`.

---

## 1. Production Bundle Size Analysis (`vite build`)

| Asset | Uncompressed Size | Gzipped Size | Notes |
|---|---:|---:|---|
| `index.html` | 1.03 kB | 0.55 kB | Entry HTML |
| `assets/index-CbJIckyt.css` | 570.55 kB | 81.96 kB | Combined Tailwind v4 + DaisyUI + Stream CSS |
| `assets/index-MrIItaCY.js` | **2,745.55 kB** | **767.37 kB** | Single main JS bundle (eagerly bundles React, Clerk, Stream Video/Chat, Monaco wrapper, Problem Bank, etc.) |
| `assets/background-filters-D2U5UBbH.es-B2Z8vsBG.js` | 199.79 kB | 56.91 kB | Stream Video background filters chunk |
| `assets/latency-chart-Bj5OSYzg.es-BxzgHBx_.js` | 139.33 kB | 49.50 kB | Stream Video latency chart chunk |
| `assets/ReactPlayerWrapper.d2ae5941-C_OS31fu.js` | 105.24 kB | 19.00 kB | Stream media wrapper chunk |
| **Total Build Output** | **3,761.49 kB (3.67 MB)** | **975.29 kB** | Vite emitted a chunk-size warning (`> 500 kB`) |

Build time: **`3.65 s`** (2,968 modules transformed).

---

## 2. Google Lighthouse Performance Results (3 Runs per Page)

### 2.1 Median Summary Comparison Across Pages

| Page Route | Cache State | Perf Score (Med / Range) | FCP (ms) | LCP (ms) | TBT (ms) | CLS | Speed Index (ms) | TTI (ms) | Total Weight (KB) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `/` (`HomePage`) | Cold cache | **46** (42–54) | 17,729 | 20,304 | 249 | 0.0117 | 17,729 | 21,104 | 3,634.8 |
| `/dashboard` | Warm (auth) | **68** (68–70) | 797 | 1,810 | 492 | 0.0069 | 1,749 | 2,330 | 7.5 (API/doc) |
| `/problems` | Warm (auth) | **65** (61–66) | 827 | 1,787 | 586 | 0.0018 | 1,800 | 2,369 | 6.9 (API/doc) |
| `/problem/two-sum` | Warm (auth) | **55** (54–55) | 818 | 1,769 | 1,645 | 0.0050 | 3,616 | 3,524 | 17.2 (2,026.6 on cold Monaco) |
| `/session/:id` | Warm (auth) | **52** (51–53) | 814 | 1,820 | 5,087 | 0.0031 | 5,327 | 7,303 | 34.5 |

### 2.2 Per-Run Lighthouse Raw Data

| Page | Run #1 (Score / FCP / LCP / TBT / CLS) | Run #2 | Run #3 |
|---|---|---|---|
| `/` | 54 / 18,605 ms / 20,660 ms / 107 ms / 0.0117 | 42 / 17,726 ms / 19,783 ms / 304 ms / 0.0117 | 46 / 17,729 ms / 20,304 ms / 249 ms / 0.0117 |
| `/dashboard` | 68 / 797 ms / 1,838 ms / 494 ms / 0.0069 | 68 / 794 ms / 1,810 ms / 427 ms / 0.0069 *(Run #3)* | 68 / 844 ms / 1,803 ms / 492 ms / 0.0048 *(Run #2)* |
| `/problems` | 66 / 754 ms / 1,759 ms / 579 ms / 0.0018 | 65 / 858 ms / 1,787 ms / 586 ms / 0.0018 | 61 / 827 ms / 1,817 ms / 796 ms / 0.0018 |
| `/problem/two-sum` | 55 / 818 ms / 1,742 ms / 1,071 ms / 0.0050 | 54 / 781 ms / 1,769 ms / 1,645 ms / 0.0050 | 55 / 840 ms / 1,835 ms / 1,848 ms / 0.0048 |
| `/session/:id` | 52 / 789 ms / 1,806 ms / 8,797 ms / 0.0031 | 53 / 814 ms / 1,820 ms / 5,087 ms / 0.0031 | 51 / 839 ms / 1,873 ms / 4,541 ms / 0.0031 |

*(Note: `/` is audited with Lighthouse's default cold cache & simulated throttling, which downloads the uncompressed 2.75 MB `index-*.js` and 570 KB CSS; authenticated routes use `disableStorageReset: true` so the static bundle is warm-cached while API calls, Monaco CDN assets, and Stream SDK initialization run live.)*

---

## 3. Playwright Browser Navigation & Resource Metrics (Unthrottled Localhost)

| Route | DOMContentLoaded (ms) | Load Event (ms) | FCP (ms) | Wall Render (ms) | Resources | JS Transferred (KB) | Total Transferred (KB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `/` (`HomePage`, cold) | 1,469 | 1,473 | 5,284 | 6,540 | 12 | 2,892.8 | 3,461.5 |
| `/dashboard` (warm SPA nav/reload) | 39 | 42 | 672 | 2,401 | 17 | 2,894.4 | 3,540.5 |
| `/problems` | 46 | 49 | 604 | 2,432 | 15 | 2,894.4 | 3,540.5 |
| `/problem/two-sum` | 45 | 50 | 624 | 3,558 | 30 | 3,658.8 | 4,400.4 |
| `/session/:id` | 51 | 55 | 608 | 2,493 | 38 | 3,655.0 | 4,396.3 |

### Key Frontend Findings
1. **Uncompressed Monolithic Initial Bundle**: `HomePage` (`/`) downloads `2,745.55 kB` of JS (`index-*.js`) + `570.55 kB` of CSS (`index-*.css`) upfront without route-level `React.lazy()` code splitting or HTTP gzip/brotli compression in `server.js`, causing `17.7 s` FCP and `20.3 s` LCP under Lighthouse simulated throttling.
2. **Main-Thread Blocking on Monaco & Session Pages**: TBT climbs from `249 ms` (`/`) and `492 ms` (`/dashboard`) to `1,645 ms` on `/problem/two-sum` (Monaco Editor) and `5,087 ms` (up to `8,797 ms`) on `/session/:id` (Monaco + Stream Video/Chat SDK + 5-second session refetch loop).
3. **Excellent Layout Stability**: CLS is consistently `< 0.012` across all 5 tested pages (`0.0018`–`0.0117`).
