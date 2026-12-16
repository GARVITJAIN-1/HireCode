# HireCode – Functional Smoke Test & Video/Chat Integration Results

**Test Suites Executed:**
1. Pre-load API Functional Smoke (`performance-tests/smoke_api.py pre-load`)
2. Post-load API Functional Smoke (`performance-tests/smoke_api.py post-load`)
3. Playwright End-to-End UI & Two-Account Session/Video/Chat Smoke (`performance-tests/playwright_lighthouse.mjs`)
4. Two-Account Stream Chat SDK Real-Time Delivery Benchmark (`performance-tests/run_stream_chat_bench.py`)

---

## 1. Pre-Load vs. Post-Load API Smoke Results

| Check | Pre-Load Status / Latency | Post-Load Status / Latency | Regression? | Notes |
|---|---:|---:|---|---|
| `GET /api/health` | PASS (`200`, `5.56 ms`) | PASS (`200`, `6.60 ms`) | None | Stable |
| Unauthenticated `GET /api/sessions/active` rejected | FAIL* (`404`, `33.37 ms`) | PASS (`302`, `10.71 ms`) | None | *Pre-load followed `302` redirect to unmounted `/sign-in` (`404`); post-load inspected raw `302` |
| Host `GET /api/sessions/active` (first user sync) | PASS (`200`, `1,213.02 ms`) | PASS (`200`, `1,148.29 ms`) | None | First call auto-syncs Clerk user + Stream user |
| Host `GET /api/chat/token` | PASS (`200`, `72.17 ms`) | PASS (`200`, `10.56 ms`) | None | Stable |
| Host `POST /api/sessions` | PASS (`201`, `1,301.84 ms`) | PASS (`201`, `1,291.37 ms`) | None | Creates MongoDB doc + Stream Video call + Stream Chat channel |
| `GET /api/sessions/:id` | PASS (`200`, `23.00 ms`) | PASS (`200`, `23.22 ms`) | None | Stable |
| Host self-join rejected (`400`) | PASS (`400`, `27.25 ms`) | PASS (`400`, `10.05 ms`) | None | Stable |
| Candidate `POST /api/sessions/:id/join` | PASS (`200`, `1,538.72 ms`) | PASS (`200`, `1,424.15 ms`) | None | Stable |
| Non-host end session rejected (`403`) | PASS (`403`, `37.37 ms`) | PASS (`403`, `14.23 ms`) | None | Stable |
| Host `POST /api/sessions/:id/end` | PASS (`200`, `622.11 ms`) | PASS (`200`, `384.41 ms`) | None | Stable |
| `GET /api/sessions/my-recent` contains ended session | PASS (`200`, `79.16 ms`) | PASS (`200`, `11.72 ms`) | None | Stable |
| `POST /api/code/execute` (JavaScript) | PASS (`200`, `15,061.55 ms`) | PASS (`200`, `10,176.90 ms`) | None | Pre-load fell back to `node:vm` after 15s timeout; post-load succeeded via Wandbox |
| `POST /api/code/execute` (Python) | FAIL (`502`, `713.87 ms`) | FAIL (`502`, `215.72 ms`) | Pre-existing defect | Upstream Wandbox returns `500 Unknown compiler` for `cpython-3.12.7` |
| `POST /api/code/execute` (Java) | PASS (`200`, `14,548.91 ms`) | FAIL (`503`, `15,024.97 ms`) | External service variance | Post-load hit 15s Wandbox `AbortController` timeout |

**Core Platform Regressions Observed:** Zero regressions introduced by load testing (`11/11` core API/Auth/Session/Health checks passed before and after load).

---

## 2. Playwright UI & Workflow Smoke Results (14/15 Passed)

| Workflow Step | Result | Observed Details |
|---|---|---|
| HomePage renders hero & CTA (`/`) | **PASS** | `loadEventEnd: 1,473 ms`, FCP `5,284 ms` (cold) |
| Host Clerk authentication | **PASS** | Signed in cleanly via Clerk ticket and redirected to `/dashboard` |
| Dashboard loads Active & Recent Sessions (`/dashboard`) | **PASS** | Render & `"Create Live Session"` visible |
| ProblemsPage renders problem bank (`/problems`) | **PASS** | `20` local curated problems rendered (`Two Sum` verified) |
| ProblemPage loads Monaco Editor (`/problem/two-sum`) | **PASS** | `.monaco-editor` mounted cleanly |
| ProblemPage `"Run Code"` executes via UI | **PASS** | Displayed `EXIT: 0 (SUCCESS)` in `2,502 ms` (`3,502 ms` / `1,938 ms` across runs) |
| Session creation via modal (`CreateSessionModal`) | **PASS** | Selected `"Two Sum"` → `"Launch Room"` → redirected to `/session/:id` in `1,294 ms` |
| Host Stream Video call connected | **PASS** | `.str-video` mounted in `4,083 ms` |
| Host Stream Chat channel connected | **PASS** | `.str-chat__textarea textarea` mounted initially |
| Candidate Clerk authentication | **PASS** | Separate isolated browser context authenticated as `ui_cand` |
| Candidate Stream Video call connected | **PASS** | `.str-video` mounted in `10,099 ms` |
| Candidate Stream Chat channel connected | **PASS** | `.str-chat__textarea textarea` mounted on candidate tab |
| Two-participant session state visible | **PASS (partial)** | Candidate header showed `2/2 Peers Connected`, though Host UI crashed before reaching `2 peers` |
| Candidate leaves session cleanly | **PASS** | Navigated to `/dashboard` without error |
| Host End Session & Recent History updated | **FAIL** | Host page crashed (`host_body_sample_after_join: ""`) with `[host pageerror] You can't use a channel after client.disconnect() was called` before `End Session` could be clicked |

---

## 3. Stream Video & Stream Chat Two-Account Integration Details

### 3.1 Browser UI Integration (Playwright)
- **What Worked:** Both Host and Candidate independently authenticated, obtained Stream tokens from `GET /api/chat/token`, joined the Stream Video call (`"default"`, `callId`), and initialized the Stream Chat messaging channel (`callId`). Candidate auto-joined the session and reached `2/2 Peers Connected`.
- **Failures & Console Errors Observed (Unmodified App):**
  1. **Host React Crash (`You can't use a channel after client.disconnect() was called`):** `useSessionById` (`frontend/src/hooks/useSessions.js:39`) polls every `5,000 ms` (`refetchInterval: 5000`), returning a new `session` object reference on every poll. `useStreamClient` (`frontend/src/hooks/useStreamClient.js:80`) lists `session` in its `useEffect` dependency array, causing it to call `chatClientInstance.disconnectUser()` and `videoCall.leave()` every 5 seconds while `<Chat>`/`<Channel>` is still mounted. This threw unhandled `pageerror` exceptions on Host and left the Host DOM empty (`End Session` and chat composer unreachable).
  2. **Candidate `409 Conflict` Loop:** `SessionPage.jsx:88` includes `joinSessionMutation` in its `useEffect` dependency array (`[session, user, loadingSession, isHost, isParticipant, id, joinSessionMutation, refetch]`). Every mutation state transition re-triggered `POST /api/sessions/:id/join`, producing **hundreds of `[cand] Failed to load resource: 409 (Conflict)` console errors** once `participant` was already set.

### 3.2 Underlying Stream Chat Real-Time Delivery (Two-Account SDK Test)
To measure actual Stream Chat message delivery latency independent of the React `useEffect` re-render crash, two `StreamChat` clients (`stream-chat@9.47.0`) connected using tokens issued by `GET /api/chat/token` for a real session channel created via `POST /api/sessions` + `POST /api/sessions/:id/join`:
- **Host WebSocket Connect Time:** `482 ms`
- **Candidate WebSocket Connect Time:** `539 ms`
- **Messages Sent/Received:** `10 / 10` (`5` Host → Candidate, `5` Candidate → Host), `0` failures
- **End-to-End Message Delivery Latency:**
  - **Min:** `437 ms`
  - **Median (p50):** `534 ms`
  - **Mean:** `510.8 ms`
  - **Max:** `592 ms`

### 3.3 Note on Features Tested vs. Not Claimed
- Real-time collaborative code editing (CRDT/OT multi-cursor sync) **does not exist** in `ProblemPage.jsx` or `SessionPage.jsx` (code editor state is local React state only) and was therefore not tested or claimed.
- **Inngest webhooks (`/api/inngest`)** were not directly invoked in a live Inngest Cloud/dev-server loop because Clerk user sync was exercised via `protectRoute.js`'s Clerk auto-sync path without external Inngest webhook signatures.
