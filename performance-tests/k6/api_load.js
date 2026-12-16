import http from "k6/http";
import { check, sleep } from "k6";
import { Counter, Rate, Trend } from "k6/metrics";

const BASE_URL = __ENV.BASE_URL || "http://localhost:3000";
const AUTH_TOKEN = __ENV.AUTH_TOKEN || "";
const SESSION_ID = __ENV.SESSION_ID || "";
const TARGET_VUS = Number(__ENV.TARGET_VUS || 1);
const RAMP_UP = __ENV.RAMP_UP || "5s";
const STEADY = __ENV.STEADY || "20s";
const RAMP_DOWN = __ENV.RAMP_DOWN || "5s";

export const healthDuration = new Trend("ep_health_duration", true);
export const activeDuration = new Trend("ep_active_sessions_duration", true);
export const recentDuration = new Trend("ep_recent_sessions_duration", true);
export const byIdDuration = new Trend("ep_session_by_id_duration", true);
export const chatTokenDuration = new Trend("ep_chat_token_duration", true);
export const unauthDuration = new Trend("ep_unauth_rejected_duration", true);

export const appErrorRate = new Rate("app_error_rate");
export const appFailedCount = new Counter("app_failed_requests");

export const status200 = new Counter("http_status_200");
export const status302 = new Counter("http_status_302");
export const status401 = new Counter("http_status_401");
export const status403 = new Counter("http_status_403");
export const status404 = new Counter("http_status_404");
export const status429 = new Counter("http_status_429");
export const status5xx = new Counter("http_status_5xx");
export const statusOther = new Counter("http_status_other");

export const options = {
  stages: [
    { duration: RAMP_UP, target: TARGET_VUS },
    { duration: STEADY, target: TARGET_VUS },
    { duration: RAMP_DOWN, target: 0 },
  ],
  thresholds: {
    // Proposed benchmark targets (logged, not guaranteed)
    http_req_duration: ["p(95)<500"],
    app_error_rate: ["rate<0.01"],
  },
};

function recordStatus(status) {
  if (status === 200) status200.add(1);
  else if (status === 302) status302.add(1);
  else if (status === 401) status401.add(1);
  else if (status === 403) status403.add(1);
  else if (status === 404) status404.add(1);
  else if (status === 429) status429.add(1);
  else if (status >= 500) status5xx.add(1);
  else statusOther.add(1);
}

export default function () {
  const authHeaders = {
    headers: {
      Authorization: `Bearer ${AUTH_TOKEN}`,
      "Content-Type": "application/json",
    },
  };

  // 1. Health check
  const rHealth = http.get(`${BASE_URL}/api/health`, { tags: { endpoint: "health" } });
  healthDuration.add(rHealth.timings.duration);
  recordStatus(rHealth.status);
  const okHealth = check(rHealth, { "health status 200": (r) => r.status === 200 });
  appErrorRate.add(!okHealth);
  if (!okHealth) appFailedCount.add(1);

  // 2. Active sessions list
  const rActive = http.get(`${BASE_URL}/api/sessions/active`, {
    ...authHeaders,
    tags: { endpoint: "sessions_active" },
  });
  activeDuration.add(rActive.timings.duration);
  recordStatus(rActive.status);
  const okActive = check(rActive, { "active sessions 200": (r) => r.status === 200 });
  appErrorRate.add(!okActive);
  if (!okActive) appFailedCount.add(1);

  // 3. Recent sessions list
  const rRecent = http.get(`${BASE_URL}/api/sessions/my-recent`, {
    ...authHeaders,
    tags: { endpoint: "sessions_recent" },
  });
  recentDuration.add(rRecent.timings.duration);
  recordStatus(rRecent.status);
  const okRecent = check(rRecent, { "recent sessions 200": (r) => r.status === 200 });
  appErrorRate.add(!okRecent);
  if (!okRecent) appFailedCount.add(1);

  // 4. Get session by ID
  if (SESSION_ID) {
    const rById = http.get(`${BASE_URL}/api/sessions/${SESSION_ID}`, {
      ...authHeaders,
      tags: { endpoint: "session_by_id" },
    });
    byIdDuration.add(rById.timings.duration);
    recordStatus(rById.status);
    const okById = check(rById, { "session by id 200": (r) => r.status === 200 });
    appErrorRate.add(!okById);
    if (!okById) appFailedCount.add(1);
  }

  // 5. Stream chat token
  const rToken = http.get(`${BASE_URL}/api/chat/token`, {
    ...authHeaders,
    tags: { endpoint: "chat_token" },
  });
  chatTokenDuration.add(rToken.timings.duration);
  recordStatus(rToken.status);
  const okToken = check(rToken, { "chat token 200": (r) => r.status === 200 });
  appErrorRate.add(!okToken);
  if (!okToken) appFailedCount.add(1);

  // 6. Auth-protected check (unauthenticated request expected to be rejected with 401/302)
  const rUnauth = http.get(`${BASE_URL}/api/sessions/active`, {
    redirects: 0,
    tags: { endpoint: "unauth_check" },
  });
  unauthDuration.add(rUnauth.timings.duration);
  recordStatus(rUnauth.status);
  const okUnauth = check(rUnauth, {
    "unauth rejected (401/302)": (r) => r.status === 401 || r.status === 302,
  });
  appErrorRate.add(!okUnauth);
  if (!okUnauth) appFailedCount.add(1);

  sleep(0.2);
}
