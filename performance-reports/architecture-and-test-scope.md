# HireCode – Architecture Overview & Performance Testing Scope

**Captured:** 2026-12-17  
**Initial Git Status:** Branch `main` (up to date with `origin/main`), working tree clean (`git status` / `git diff --stat` empty).

---

## 1. Existing Application Architecture (Verified from Source Code)

### 1.1 High-Level Stack
- **Frontend (`frontend/`)**: React 19 (`react@19.2.6`), Vite (`vite@8.0.12`), React Router v7 (`react-router@7.18.0`), TanStack Query v5 (`@tanstack/react-query@5.101.0`), Tailwind CSS v4 + DaisyUI v5, Monaco Editor (`@monaco-editor/react@4.7.0`), Clerk (`@clerk/clerk-react@5.61.8`), Stream Video React SDK (`@stream-io/video-react-sdk@1.38.0`), Stream Chat React (`stream-chat-react@14.5.0`), Axios (`axios@1.18.0`).
- **Backend (`backend/`)**: Node.js (ESM), Express v5 (`express@5.2.1`), Mongoose v9 (`mongoose@9.6.3`), Clerk Express (`@clerk/express@2.1.27`), Stream Node SDK (`@stream-io/node-sdk@0.7.59`), Stream Chat (`stream-chat@9.47.0`), Inngest (`inngest@4.5.0`), CORS, `dotenv`.
- **Database**: MongoDB via Mongoose (`User` and `Session` models).
- **External Integrations**:
  - **Clerk** (`pk_test_*` / `sk_test_*` dev/test instance): Authentication via `clerkMiddleware()` and `requireAuth()`, plus auto-sync fallback in `protectRoute.js` using `clerkClient.users.getUser(clerkId)`.
  - **Stream Video & Stream Chat**: Video call creation/termination (`streamClient.video.call("default", callId)`), chat channel creation/member management (`chatClient.channel("messaging", callId)`), and client token minting (`chatClient.createToken(clerkId)`).
  - **Wandbox API + Local Node VM**: Remote compilation/execution via `POST https://wandbox.org/api/compile.json` (15s timeout) for JavaScript (`nodejs-20.17.0`), Python (`cpython-3.12.7`), and Java (`openjdk-jdk-21+35`), with a local `node:vm` fallback (`timeout: 4000`) exclusively for JavaScript when Wandbox fails or returns non-OK.
  - **Inngest**: Background webhook handlers at `/api/inngest` for `clerk/user.created` (`sync-user`) and `clerk/user.deleted` (`delete-user-from-db`).
  - **Codeforces Public API (Client-side)**: `ProblemsPage.jsx` optionally fetches `https://codeforces.com/api/problemset.problems` when switching to the Codeforces tab.

### 1.2 Verified API Endpoints (`backend/src/server.js` & `backend/src/routes/*`)

| Method | Path | Auth (`protectRoute`) | Controller / Behavior |
|---|---|---|---|
| `GET` | `/api/health` | Public | Returns `200` `{ msg: "success from ff apiss 12345 ff" }` |
| `USE` | `/api/inngest` | Inngest serve | Serves Inngest `syncUser` and `deleteUserFromDB` functions |
| `GET` | `/api/chat/token` | Protected | Calls `chatClient.createToken(req.user.clerkId)`; returns `{ token, userId, userName, userImage }` |
| `POST` | `/api/sessions` | Protected | Validates `{ problem, difficulty }`, creates `Session` in MongoDB, creates Stream Video call and Stream Chat channel (`201`) |
| `GET` | `/api/sessions/active` | Protected | Finds `status: "active"` sessions, populates `host`, sorts `-createdAt`, limit 20 (`200`) |
| `GET` | `/api/sessions/my-recent` | Protected | Finds `status: "completed"` where `host` or `participant` is `req.user._id`, sorts `-createdAt`, limit 20 (`200`) |
| `GET` | `/api/sessions/:id` | Protected | Finds `Session` by ID, populates `host` and `participant` (`200` or `404`) |
| `POST` | `/api/sessions/:id/join` | Protected | Checks active status, prevents host self-join (`400`), prevents full room (`409`), sets `participant` and adds member to Stream Chat channel (`200`) |
| `POST` | `/api/sessions/:id/end` | Protected | Verifies host (`403`), checks not already completed (`400`), calls Stream `call.end()`, sets `status: "completed"` (`200`) |
| `POST` | `/api/code/execute` | Public (no `protectRoute`) | Validates `{ language, code }`, invokes Wandbox API (15s timeout), falls back to local `node:vm` (4s timeout) for JS on failure (`200`/`400`/`502`/`503`) |

### 1.3 Verified Data Models (`backend/src/models/`)
- **User**: `name` (String, required), `email` (String, required, unique), `profileImage` (String), `clerkId` (String, required, unique), `timestamps: true`.
- **Session**: `problem` (String, required), `difficulty` (enum: `["easy", "medium", "hard"]`, required), `host` (ObjectId ref `User`, required), `participant` (ObjectId ref `User`, default `null`), `status` (enum: `["active", "completed"]`, default `"active"`), `callId` (String), `timestamps: true`.

### 1.4 Verified Frontend Routes (`frontend/src/App.jsx`)
- `/` (`HomePage`) — redirects to `/dashboard` when signed in.
- `/dashboard` (`DashboardPage`) — protected; requires Clerk sign-in.
- `/problems` (`ProblemsPage`) — protected; local curated bank (`PROBLEMS` in `frontend/src/data/problems.js`) + optional Codeforces API tab.
- `/problem/:id` (`ProblemPage`) — protected; split-pane description, Monaco Editor, OutputPanel.
- `/session/:id` (`SessionPage`) — protected; 3-column layout (Problem Description, Monaco Editor + OutputPanel, Stream Video + Stream Chat). Note: code editor state is local React state (no real-time collaborative code sync implemented).

---

## 2. Testing Scope & Safety Plan

### 2.1 Environment Isolation Strategy
- **No modifications** to any existing source files, dependencies, `.env` files, or production data.
- **Database Isolation**: Launch a dedicated local MongoDB instance (`mongod` on port `27019`, data stored temporarily under `performance-tests/.tmp-mongo` and cleaned up or kept isolated) and pass `DB_URL=mongodb://127.0.0.1:27019/hirecode_perf_test` in the spawned backend process environment (`dotenv` preserves pre-set environment variables without modifying `backend/.env`).
- **Disposable Test Accounts**: Use the configured Clerk test instance (`pk_test_` / `sk_test_`) to provision isolated disposable test users (e.g., `perf-host` and `perf-candidate`), mint short-lived session JWTs for API/browser testing, and delete test users/data after testing.
- **External API Rate Safety**:
  - `POST /api/sessions` and `POST /api/sessions/:id/end` call Stream APIs; avoid hammering Stream with high-VU loops on write endpoints—test session creation/join/end sequentially or at low controlled concurrency, while running full 1/5/10/25 VU k6 load profiles on backend read/auth/health endpoints (`/api/health`, `/api/sessions/active`, `/api/sessions/my-recent`, `/api/sessions/:id`, `/api/chat/token`).
  - `POST /api/code/execute` calls the public third-party Wandbox API; run structured per-language benchmarks sequentially/controlled so we do not abuse Wandbox rate limits.

### 2.2 Test Suites Planned
1. **Functional Smoke Tests (Pre- & Post-Load)**: API + Playwright UI/auth/session/editor/execution/video/chat verification.
2. **k6 API Load Tests**: 1, 5, 10, 25 VUs with gradual ramp-up/ramp-down against verified endpoints (unauthenticated & Clerk-authenticated).
3. **Code Execution Benchmarks**: JavaScript, Python, Java across 7 scenarios (simple, arithmetic, array/string, syntax/compile error, runtime error, large reasonable input, timeout/limit test), separating backend overhead vs Wandbox vs local VM fallback.
4. **Frontend Performance (Lighthouse + Playwright + Bundle Inspection)**: Multi-run Lighthouse audits on `frontend/dist` served via `vite preview` (and/or dev vs preview comparison), bundle size inspection of `frontend/dist/assets`, and Playwright navigation/Web Vitals/smoke checks across `/`, `/dashboard`, `/problems`, `/problem/two-sum`, and `/session/:id`.
5. **Stream Video & Chat Integration Verification**: Two-account verification via Playwright/Stream SDKs for call join, participant visibility, chat channel watch, and message send/receive latency.
