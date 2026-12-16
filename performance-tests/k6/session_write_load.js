import http from "k6/http";
import { check, sleep } from "k6";
import { Counter, Rate, Trend } from "k6/metrics";

const BASE_URL = __ENV.BASE_URL || "http://localhost:3000";
const HOST_TOKEN = __ENV.HOST_TOKEN || "";
const CAND_TOKEN = __ENV.CAND_TOKEN || "";
const TARGET_VUS = Number(__ENV.TARGET_VUS || 1);
const ITERATIONS = Number(__ENV.ITERATIONS || 5);

export const createDuration = new Trend("ep_create_session_duration", true);
export const joinDuration = new Trend("ep_join_session_duration", true);
export const endDuration = new Trend("ep_end_session_duration", true);

export const lifecycleErrorRate = new Rate("lifecycle_error_rate");
export const lifecycleFailedCount = new Counter("lifecycle_failed_requests");
export const status200 = new Counter("http_status_200");
export const status201 = new Counter("http_status_201");
export const status4xx = new Counter("http_status_4xx");
export const status5xx = new Counter("http_status_5xx");

export const options = {
  scenarios: {
    lifecycle: {
      executor: "shared-iterations",
      vus: TARGET_VUS,
      iterations: ITERATIONS,
      maxDuration: "60s",
    },
  },
  thresholds: {
    lifecycle_error_rate: ["rate<0.05"],
  },
};

function trackStatus(status) {
  if (status === 200) status200.add(1);
  else if (status === 201) status201.add(1);
  else if (status >= 400 && status < 500) status4xx.add(1);
  else if (status >= 500) status5xx.add(1);
}

export default function () {
  const hostHeaders = {
    headers: {
      Authorization: `Bearer ${HOST_TOKEN}`,
      "Content-Type": "application/json",
    },
  };
  const candHeaders = {
    headers: {
      Authorization: `Bearer ${CAND_TOKEN}`,
      "Content-Type": "application/json",
    },
  };

  const payload = JSON.stringify({ problem: "Two Sum", difficulty: "easy" });
  const rCreate = http.post(`${BASE_URL}/api/sessions`, payload, hostHeaders);
  createDuration.add(rCreate.timings.duration);
  trackStatus(rCreate.status);
  const okCreate = check(rCreate, { "create 201": (r) => r.status === 201 });
  lifecycleErrorRate.add(!okCreate);
  if (!okCreate) {
    lifecycleFailedCount.add(1);
    return;
  }

  const sessionId = rCreate.json("session._id");
  if (!sessionId) return;

  const rJoin = http.post(`${BASE_URL}/api/sessions/${sessionId}/join`, null, candHeaders);
  joinDuration.add(rJoin.timings.duration);
  trackStatus(rJoin.status);
  const okJoin = check(rJoin, { "join 200": (r) => r.status === 200 });
  lifecycleErrorRate.add(!okJoin);
  if (!okJoin) lifecycleFailedCount.add(1);

  const rEnd = http.post(`${BASE_URL}/api/sessions/${sessionId}/end`, null, hostHeaders);
  endDuration.add(rEnd.timings.duration);
  trackStatus(rEnd.status);
  const okEnd = check(rEnd, { "end 200": (r) => r.status === 200 });
  lifecycleErrorRate.add(!okEnd);
  if (!okEnd) lifecycleFailedCount.add(1);

  sleep(0.3);
}
