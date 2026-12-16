# HireCode – Performance Findings, Bottlenecks & Future Recommendations

*(Documented strictly from observed measurements and source inspection. No application files were modified.)*

---

## 1. Critical Bugs & Reliability Bottlenecks Identified

### 1.1 Stream Client Teardown/Reconnect Crash Every 5 Seconds (`SessionPage.jsx` + `useSessions.js` + `useStreamClient.js`)
- **Evidence:** Playwright captured `[host pageerror] You can't use a channel after client.disconnect() was called`, followed by an empty Host DOM and failure to interact with Chat or `End Session`. Lighthouse on `/session/:id` also recorded extreme main-thread blocking (`TBT: 5,087 ms` median, `8,797 ms` max).
- **Root Cause:** `useSessionById` (`frontend/src/hooks/useSessions.js:39`) sets `refetchInterval: 5000`, producing a new `session` object reference every 5 seconds. `useStreamClient` (`frontend/src/hooks/useStreamClient.js:80`) uses `[session, loadingSession, isHost, isParticipant]` as its `useEffect` dependency array. Every 5s poll triggers the cleanup (`videoCall.leave()`, `chatClientInstance.disconnectUser()`, `disconnectStreamClient()`) and re-initializes Stream Video & Chat from scratch.
- **Future Recommendation:** Depend only on primitive stable identifiers (`session?.callId`, `session?.status === "completed"`, `isHost`, `isParticipant`) in `useStreamClient`'s `useEffect`, and guard cleanup with an `isMounted` / initialized ref.

### 1.2 Infinite `409 Conflict` API Loop on Session Join (`SessionPage.jsx`)
- **Evidence:** Playwright recorded ~400 `[cand] Failed to load resource: 409 (Conflict)` errors on Candidate's `/session/:id` page.
- **Root Cause:** `SessionPage.jsx:88` includes `joinSessionMutation` (the mutable object returned by `useMutation`) in the `useEffect` dependency array. When `mutate()` updates `joinSessionMutation.status` / `isPending`, the effect re-runs immediately and fires `POST /api/sessions/:id/join` repeatedly before `refetch` updates `isParticipant`.
- **Future Recommendation:** Remove `joinSessionMutation` from the dependency array (or extract `const { mutate: joinSession, isPending } = joinSessionMutation` and guard with a `hasAttemptedJoin` ref).

### 1.3 Python Code Execution Broken (`0%` Success Rate) & External Compiler Rate-Limiting (`code.controller.js`)
- **Evidence:** `19/19` Python benchmark requests and both pre/post-load Python smoke tests returned HTTP `502` (`200–421 ms`). Direct Node `fetch` probe confirmed Wandbox returns `HTTP 500 Error: Unknown compiler` for `cpython-3.12.7`. Under sequential testing, Java (`openjdk-jdk-21+35`) also hit `HTTP 429 Error: Too many requests` (14/19 runs returned `502`), and `while(true){}` timed out at `15,000 ms` (`503`).
- **Root Cause:** `COMPILER_MAP.python` in `backend/src/controllers/code.controller.js:7` specifies `cpython-3.12.7`, which is no longer listed in `https://wandbox.org/api/list.json` (currently `cpython-3.12.16`, `cpython-3.13.18`, etc.). Only JavaScript has a local `node:vm` fallback; furthermore, when Wandbox hangs on JS, HireCode waits the full `15,000 ms` `AbortController` timeout before falling back to `runJsLocally` (which finishes in `< 250 ms`).
- **Future Recommendation:** Dynamically resolve or update compiler tags via Wandbox's `/api/list.json` (or migrate to self-hosted isolated Judge0/Piston/containerized runners), surface upstream HTTP `429`/compiler error details instead of masking all non-OK responses as `502`, and reduce JS remote timeout or run JS locally first if sandboxing requirements permit.

---

## 2. Frontend Performance Bottlenecks

### 2.1 Unsplit `2.75 MB` Main JS Bundle & Missing HTTP Compression
- **Evidence:** `vite build` produces `assets/index-MrIItaCY.js` (`2,745.55 kB` raw / `767.37 kB` gzipped) and `assets/index-CbJIckyt.css` (`570.55 kB` raw / `81.96 kB` gzipped). Under Lighthouse desktop throttling on `/` (`HomePage`), cold-load FCP is **`17,729 ms`** and LCP is **`20,304 ms`** (Performance Score **`46/100`**), even though `/` renders only a static marketing page.
- **Root Cause:** `frontend/src/App.jsx` statically imports `DashboardPage`, `ProblemsPage`, `ProblemPage`, and `SessionPage` (which pull in `@monaco-editor/react`, `@stream-io/video-react-sdk`, `stream-chat-react`, and `PROBLEMS` data) into the root bundle. Additionally, `backend/src/server.js` serves `frontend/dist` with `express.static(distPath)` without `compression` (gzip/brotli) middleware.
- **Future Recommendation:** Introduce `React.lazy()` + `<Suspense>` route-based code splitting for `/dashboard`, `/problems`, `/problem/:id`, and `/session/:id`; enable gzip/brotli compression at the reverse proxy or Express layer (`compression`); and extract `PROBLEMS` data or lazy-load Monaco/Stream SDKs only on editor/session routes.

### 2.2 High Total Blocking Time on Editor & Session Routes
- **Evidence:** Lighthouse TBT rises from `492 ms` (`/dashboard`) to `1,645 ms` (`/problem/two-sum`) and `5,087 ms` (`/session/:id`).
- **Future Recommendation:** Defer Monaco Editor mounting until idle/visible and resolve the `useStreamClient` 5-second re-initialization loop.

---

## 3. Backend API & Auth Bottlenecks

### 3.1 Synchronous External Stream Calls on Session Write Endpoints
- **Evidence:** Read endpoints average `3–28 ms`, whereas `POST /api/sessions` averages `934–980 ms` (`p95: 1,076–1,135 ms`), `POST /api/sessions/:id/join` averages `502–546 ms`, and `POST /api/sessions/:id/end` averages `360–457 ms`. Backend CPU during 5-VU write tests was only `7.02%` avg.
- **Root Cause:** `createSession` sequentially awaits MongoDB `Session.create`, `streamClient.video.call(...).getOrCreate()`, and `channel.create()`.
- **Future Recommendation:** Run Stream Video call creation and Stream Chat channel creation concurrently via `Promise.all()` after `Session.create()`, and add timeouts/retry guards around Stream SDK calls.

### 3.2 First-Request Clerk + Stream Auto-Sync Latency (`~1.15–1.21 s`)
- **Evidence:** In `smoke_api.py`, a newly created Clerk user's first `GET /api/sessions/active` took `1,148–1,213 ms`, compared to `10.42 ms` avg on subsequent calls.
- **Root Cause:** `protectRoute.js` synchronously calls `clerkClient.users.getUser()`, `User.create()`, and `upsertStreamUser()` on cache miss in MongoDB.

### 3.3 Unauthenticated API Requests Redirect (`302`) Instead of Returning `401 JSON`
- **Evidence:** Unauthenticated `GET /api/sessions/active` returned HTTP `302` (`1.48–8.36 ms`), which HTTP clients following redirects resolved to `404` (`33.37 ms`) in dev because `/sign-in` is not an Express route.
- **Root Cause:** `requireAuth()` in `@clerk/express` defaults to redirect behavior for unauthenticated requests rather than returning `401` JSON for `/api/*` routes.

### 3.4 Single-Core Node Event Loop Saturation Around 25 VUs
- **Evidence:** At 25 VUs (`369.62 RPS`), Node.js process CPU hit `74.89%` avg (`112.50%` peak) and overall `p95` rose ~3.8x from `18.81 ms` (10 VUs) to `71.12 ms` (25 VUs), driven primarily by per-request Clerk JWT verification (`clerkMiddleware()` + `requireAuth()`) and Mongoose serialization.
- **Future Recommendation:** Run multiple Node.js worker processes (e.g., cluster mode / PM2 / container horizontal replicas) behind a load balancer when targeting >200–300 RPS.

### 3.5 Missing MongoDB Indexes on Session Queries & Unbounded `PROBLEMS` / Codeforces Tab
- **Evidence (Code Inspection):** `Session.js` has no indexes on `status`, `host`, `participant`, or `createdAt` (`getActiveSessions` queries `{ status: "active" }` sorted by `createdAt: -1`; `getMyRecentSessions` queries `{ status: "completed", $or: [{ host }, { participant }] }`). Under our 8-document isolated dataset this was sub-10 ms, but collection scans will degrade as `sessions` grows.
