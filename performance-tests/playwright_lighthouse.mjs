import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";
import lighthouse from "lighthouse";
import * as chromeLauncher from "chrome-launcher";

const FRONTEND_URL = process.env.BASE_FRONTEND_URL || "http://localhost:5173";
const HOST_TICKET = process.env.HOST_TICKET || "";
const CAND_TICKET = process.env.CAND_TICKET || "";
const LH_TICKET = process.env.LH_TICKET || "";
const RESULTS_DIR = path.resolve("performance-tests/results");
const CHROME_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

fs.mkdirSync(RESULTS_DIR, { recursive: true });

async function signInWithTicket(page, ticket) {
  await page.goto(`${FRONTEND_URL}/?__clerk_ticket=${encodeURIComponent(ticket)}`, {
    waitUntil: "networkidle",
    timeout: 30000,
  });
  // Wait for Clerk to redirect to /dashboard or sign in
  try {
    await page.waitForURL(/\/dashboard/, { timeout: 15000 });
    return true;
  } catch {
    // Fallback: drive window.Clerk.client.signIn if query param didn't auto-redirect
    const ok = await page.evaluate(async (t) => {
      if (!window.Clerk) return false;
      await window.Clerk.load();
      if (window.Clerk.user) return true;
      const res = await window.Clerk.client.signIn.create({ strategy: "ticket", ticket: t });
      if (res.status === "complete" && res.createdSessionId) {
        await window.Clerk.setActive({ session: res.createdSessionId });
        return true;
      }
      return false;
    }, ticket);
    if (ok) {
      await page.goto(`${FRONTEND_URL}/dashboard`, { waitUntil: "networkidle", timeout: 25000 });
      return true;
    }
    return false;
  }
}

async function measurePageMetrics(page, targetUrl, waitSelector) {
  await page.evaluate(() => {
    window.__perfMetrics = { lcp: null, cls: 0, fcp: null };
    try {
      new PerformanceObserver((list) => {
        for (const e of list.getEntries()) {
          if (e.name === "first-contentful-paint") window.__perfMetrics.fcp = e.startTime;
        }
      }).observe({ type: "paint", buffered: true });
      new PerformanceObserver((list) => {
        const entries = list.getEntries();
        if (entries.length) window.__perfMetrics.lcp = entries[entries.length - 1].startTime;
      }).observe({ type: "largest-contentful-paint", buffered: true });
      new PerformanceObserver((list) => {
        for (const e of list.getEntries()) {
          if (!e.hadRecentInput) window.__perfMetrics.cls += e.value;
        }
      }).observe({ type: "layout-shift", buffered: true });
    } catch {}
  }).catch(() => {});

  const t0 = Date.now();
  await page.goto(targetUrl, { waitUntil: "load", timeout: 30000 });
  if (waitSelector) {
    await page.waitForSelector(waitSelector, { timeout: 25000 });
  }
  await page.waitForTimeout(1500);
  const wallLoadMs = Date.now() - t0;

  const metrics = await page.evaluate(() => {
    const nav = performance.getEntriesByType("navigation")[0];
    const paints = performance.getEntriesByType("paint");
    const fcpEntry = paints.find((p) => p.name === "first-contentful-paint");
    const resources = performance.getEntriesByType("resource");
    const jsBytes = resources
      .filter((r) => r.initiatorType === "script" || r.name.endsWith(".js"))
      .reduce((acc, r) => acc + (r.transferSize || r.encodedBodySize || 0), 0);
    const totalBytes = resources.reduce((acc, r) => acc + (r.transferSize || r.encodedBodySize || 0), 0);
    return {
      url: location.pathname,
      domContentLoadedMs: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
      loadEventMs: nav ? Math.round(nav.loadEventEnd) : null,
      fcpMs: fcpEntry ? Math.round(fcpEntry.startTime) : null,
      lcpMs: window.__perfMetrics?.lcp ? Math.round(window.__perfMetrics.lcp) : null,
      cls: window.__perfMetrics?.cls != null ? Number(window.__perfMetrics.cls.toFixed(4)) : null,
      resourceCount: resources.length,
      jsTransferKB: Number((jsBytes / 1024).toFixed(1)),
      totalTransferKB: Number((totalBytes / 1024).toFixed(1)),
    };
  });
  metrics.wallRenderMs = wallLoadMs;
  return metrics;
}

async function runPlaywrightSmokeAndRealtime() {
  const browser = await chromium.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: [
      "--headless=new",
      "--use-fake-ui-for-media-stream",
      "--use-fake-device-for-media-stream",
      "--no-sandbox",
      "--disable-dev-shm-usage",
    ],
  });

  const smokeResults = [];
  const pageTimings = {};
  const realtimeMetrics = {
    video_call_connected_host: false,
    video_call_connected_candidate: false,
    participant_count_reached_2: false,
    chat_connected_host: false,
    chat_connected_candidate: false,
    chat_messages: [],
    console_errors: [],
    session_ended_and_in_history: false,
  };
  let lighthouseSessionId = null;

  const rec = (name, passed, detail = "") => {
    smokeResults.push({ name, passed, detail });
    console.log(`[UI ${passed ? "PASS" : "FAIL"}] ${name} ${detail}`);
  };

  try {
    // 1. Public HomePage check
    const pubCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const pubPage = await pubCtx.newPage();
    pageTimings.home = await measurePageMetrics(pubPage, `${FRONTEND_URL}/`, "text=HireCode");
    const homeOk = await pubPage.locator("text=The IDE-Grade Platform").isVisible().catch(() => false);
    rec("HomePage renders hero & CTA", homeOk, `load=${pageTimings.home.loadEventMs}ms`);
    await pubCtx.close();

    // 2. Host context sign in
    const hostCtx = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      permissions: ["camera", "microphone"],
    });
    const hostPage = await hostCtx.newPage();
    hostPage.on("console", (msg) => {
      if (msg.type() === "error") realtimeMetrics.console_errors.push(`[host] ${msg.text()}`);
    });
    hostPage.on("pageerror", (err) => {
      realtimeMetrics.console_errors.push(`[host pageerror] ${err.message}`);
    });
    hostPage.on("dialog", async (dlg) => {
      await dlg.accept();
    });

    const hostSignedIn = await signInWithTicket(hostPage, HOST_TICKET);
    rec("Host Clerk authentication", hostSignedIn);

    if (hostSignedIn) {
      pageTimings.dashboard = await measurePageMetrics(hostPage, `${FRONTEND_URL}/dashboard`, "text=Create Live Session");
      rec("Dashboard loads Active & Recent Sessions", await hostPage.locator("text=Create Live Session").isVisible());

      pageTimings.problems = await measurePageMetrics(hostPage, `${FRONTEND_URL}/problems`, "text=Two Sum");
      rec("ProblemsPage renders local problem bank", await hostPage.locator("text=Two Sum").first().isVisible());

      pageTimings.problem_detail = await measurePageMetrics(hostPage, `${FRONTEND_URL}/problem/two-sum`, ".monaco-editor");
      const monacoVisible = await hostPage.locator(".monaco-editor").first().isVisible();
      rec("ProblemPage loads Monaco Editor", monacoVisible);

      // Run code via UI button on ProblemPage
      const tRun0 = Date.now();
      await hostPage.getByRole("button", { name: /Run Code/i }).click();
      await hostPage.waitForSelector("text=/EXIT: [01]/", { timeout: 25000 });
      const runMs = Date.now() - tRun0;
      const runBadge = await hostPage.locator("text=/EXIT: [01]/").first().textContent();
      rec("ProblemPage Run Code executes via UI", !!runBadge, `${runBadge} in ${runMs}ms`);

      // Create Live Session via UI Modal
      await hostPage.goto(`${FRONTEND_URL}/dashboard`, { waitUntil: "networkidle", timeout: 25000 });
      await hostPage.getByRole("button", { name: /Create Live Session/i }).click();
      await hostPage.locator(".modal-box >> text=Two Sum").first().click();
      const tCreate0 = Date.now();
      await hostPage.getByRole("button", { name: /Launch Room/i }).click();
      await hostPage.waitForURL(/\/session\/[a-f0-9]+/, { timeout: 25000 });
      const createUiMs = Date.now() - tCreate0;
      const sessionUrl = hostPage.url();
      const sessionId = sessionUrl.split("/session/")[1];
      rec("Create Session via Modal redirects to /session/:id", !!sessionId, `id=${sessionId} (${createUiMs}ms)`);

      pageTimings.session = await measurePageMetrics(hostPage, sessionUrl, ".monaco-editor");

      // Wait for Host Stream Video & Chat initialization
      const tVidHost0 = Date.now();
      try {
        await hostPage.waitForSelector(".str-video", { timeout: 25000 });
        realtimeMetrics.video_call_connected_host = true;
        realtimeMetrics.host_video_init_ms = Date.now() - tVidHost0;
      } catch {}
      rec("Host Stream Video call connected", realtimeMetrics.video_call_connected_host);

      try {
        await hostPage.waitForSelector(".str-chat__textarea textarea", { timeout: 25000 });
        realtimeMetrics.chat_connected_host = true;
      } catch {}
      rec("Host Stream Chat channel connected", realtimeMetrics.chat_connected_host);

      // 3. Candidate context joins the same session
      const candCtx = await browser.newContext({
        viewport: { width: 1440, height: 900 },
        permissions: ["camera", "microphone"],
      });
      const candPage = await candCtx.newPage();
      candPage.on("console", (msg) => {
        if (msg.type() === "error") realtimeMetrics.console_errors.push(`[cand] ${msg.text()}`);
      });

      const candSignedIn = await signInWithTicket(candPage, CAND_TICKET);
      rec("Candidate Clerk authentication", candSignedIn);

      if (candSignedIn) {
        const tJoin0 = Date.now();
        await candPage.goto(sessionUrl, { waitUntil: "load", timeout: 30000 });
        try {
          await candPage.waitForSelector(".str-video", { timeout: 25000 });
          realtimeMetrics.video_call_connected_candidate = true;
          realtimeMetrics.cand_video_init_ms = Date.now() - tJoin0;
        } catch {}
        rec("Candidate Stream Video call connected", realtimeMetrics.video_call_connected_candidate);

        try {
          await candPage.waitForSelector(".str-chat__textarea textarea", { timeout: 25000 });
          realtimeMetrics.chat_connected_candidate = true;
        } catch {}
        rec("Candidate Stream Chat channel connected", realtimeMetrics.chat_connected_candidate);

        // Verify 2 peers visible (check both host VideoCallUI peer counter & candidate session header)
        console.log("[Diag] hostPage.url() after cand join:", hostPage.url());
        const hostVideoText = await hostPage.locator(".str-video").first().innerText().catch(() => "");
        const candBodyText = await candPage.locator("body").innerText().catch(() => "");
        realtimeMetrics.host_url_after_cand_join = hostPage.url();
        realtimeMetrics.host_body_sample_after_join = (await hostPage.locator("body").innerText().catch(() => "")).slice(0, 250);
        realtimeMetrics.host_video_text_sample = hostVideoText.slice(0, 200);
        realtimeMetrics.cand_header_has_2_of_2 = /2\/2 Peers Connected/i.test(candBodyText);
        try {
          await hostPage.waitForSelector("text=/2 peers/i", { timeout: 15000 });
          realtimeMetrics.participant_count_reached_2 = true;
        } catch {
          realtimeMetrics.participant_count_reached_2 = realtimeMetrics.cand_header_has_2_of_2;
        }
        rec(
          "Two-participant Stream/Session state visible",
          realtimeMetrics.participant_count_reached_2,
          `host_2peers=${/2 peers/i.test(hostVideoText)}, cand_2of2=${realtimeMetrics.cand_header_has_2_of_2}`
        );

        // Measure Chat message delivery latency (Host -> Candidate and Candidate -> Host)
        try {
          await hostPage.waitForSelector(".str-chat__textarea textarea, textarea[data-testid='message-input'], .str-chat textarea", { timeout: 10000 });
          await candPage.waitForSelector(".str-chat__textarea textarea, textarea[data-testid='message-input'], .str-chat textarea", { timeout: 10000 });
          realtimeMetrics.host_chat_input_visible_after_join = true;
          realtimeMetrics.cand_chat_input_visible_after_join = true;
          for (let i = 1; i <= 3; i++) {
            const msgText = `perf-host-msg-${i}-${Date.now()}`;
            const box = hostPage.locator(".str-chat__textarea textarea, textarea[data-testid='message-input'], .str-chat textarea").first();
            await box.click({ timeout: 10000 });
            await box.fill(msgText);
            const tSend = performance.now();
            await box.press("Enter");
            await candPage.waitForSelector(`text=${msgText}`, { timeout: 15000 });
            const deliveryMs = Math.round(performance.now() - tSend);
            realtimeMetrics.chat_messages.push({ direction: "host->cand", msg: msgText, delivery_ms: deliveryMs });
            console.log(`[Chat Latency] host->cand #${i}: ${deliveryMs} ms`);
            await hostPage.waitForTimeout(200);
          }

          const replyText = `perf-cand-reply-${Date.now()}`;
          const cBox = candPage.locator(".str-chat__textarea textarea, textarea[data-testid='message-input'], .str-chat textarea").first();
          await cBox.click({ timeout: 10000 });
          await cBox.fill(replyText);
          const tReply = performance.now();
          await cBox.press("Enter");
          await hostPage.waitForSelector(`text=${replyText}`, { timeout: 15000 });
          const replyMs = Math.round(performance.now() - tReply);
          realtimeMetrics.chat_messages.push({ direction: "cand->host", msg: replyText, delivery_ms: replyMs });
          console.log(`[Chat Latency] cand->host: ${replyMs} ms`);
        } catch (chatErr) {
          realtimeMetrics.chat_error = chatErr.message;
          console.warn("[Chat Warning]", chatErr.message);
        }

        // Candidate leaves session
        await candPage.goto(`${FRONTEND_URL}/dashboard`, { waitUntil: "networkidle", timeout: 20000 });
        rec("Candidate leaves session cleanly", candPage.url().includes("/dashboard"));
      }
      await candCtx.close();

      // Host ends session and checks history
      try {
        console.log("[Diag] hostPage.url() before End Session:", hostPage.url());
        await hostPage.getByRole("button", { name: /End Session/i }).click({ timeout: 10000 });
        await hostPage.waitForURL(/\/dashboard/, { timeout: 20000 });
        await hostPage.waitForTimeout(1500);
        const recentVisible = await hostPage.locator("text=Two Sum").first().isVisible().catch(() => false);
        realtimeMetrics.session_ended_and_in_history = hostPage.url().includes("/dashboard") && recentVisible;
      } catch (endErr) {
        realtimeMetrics.end_session_error = endErr.message;
      }
      rec("End Session & Recent History updated", realtimeMetrics.session_ended_and_in_history);

      // Create one active session specifically for Lighthouse /session/:id audit
      try {
        if (!hostPage.url().includes("/dashboard")) {
          await hostPage.goto(`${FRONTEND_URL}/dashboard`, { waitUntil: "networkidle", timeout: 25000 });
        }
        await hostPage.getByRole("button", { name: /Create Live Session/i }).click({ timeout: 10000 });
        await hostPage.locator(".modal-box >> text=Two Sum").first().click({ timeout: 10000 });
        await hostPage.getByRole("button", { name: /Launch Room/i }).click({ timeout: 10000 });
        await hostPage.waitForURL(/\/session\/[a-f0-9]+/, { timeout: 25000 });
        lighthouseSessionId = hostPage.url().split("/session/")[1];
      } catch (lhSessErr) {
        console.warn("[Lighthouse session creation warning]", lhSessErr.message);
      }
    }

    await hostCtx.close();
  } finally {
    await browser.close();
  }

  return { smokeResults, pageTimings, realtimeMetrics, lighthouseSessionId };
}

function summarizeLhRuns(runs) {
  const pick = (key) => runs.map((r) => r[key]).filter((v) => typeof v === "number");
  const stats = (arr) => {
    if (!arr.length) return null;
    const s = [...arr].sort((a, b) => a - b);
    const mid = Math.floor(s.length / 2);
    const med = s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
    const avg = s.reduce((a, b) => a + b, 0) / s.length;
    return {
      min: Number(s[0].toFixed(3)),
      median: Number(med.toFixed(3)),
      mean: Number(avg.toFixed(3)),
      max: Number(s[s.length - 1].toFixed(3)),
    };
  };
  return {
    runs,
    summary: {
      performance_score: stats(pick("performance_score")),
      fcp_ms: stats(pick("fcp_ms")),
      lcp_ms: stats(pick("lcp_ms")),
      tbt_ms: stats(pick("tbt_ms")),
      cls: stats(pick("cls")),
      speed_index_ms: stats(pick("speed_index_ms")),
      tti_ms: stats(pick("tti_ms")),
      total_byte_weight_kb: stats(pick("total_byte_weight_kb")),
    },
  };
}

async function runLighthouseAudits(lighthouseSessionId) {
  const lhPort = 9229;
  const userDataDir = path.resolve("performance-tests/.tmp-lh-profile");
  fs.rmSync(userDataDir, { recursive: true, force: true });
  fs.mkdirSync(userDataDir, { recursive: true });

  const ctx = await chromium.launchPersistentContext(userDataDir, {
    executablePath: CHROME_PATH,
    headless: true,
    args: [
      "--headless=new",
      `--remote-debugging-port=${lhPort}`,
      "--no-sandbox",
      "--disable-dev-shm-usage",
      "--use-fake-ui-for-media-stream",
      "--use-fake-device-for-media-stream",
    ],
  });

  const results = {};
  try {
    const auditOne = async (url, disableStorageReset) => {
      const runnerResult = await lighthouse(url, {
        port: lhPort,
        output: "json",
        logLevel: "error",
        onlyCategories: ["performance"],
        disableStorageReset,
        formFactor: "desktop",
        screenEmulation: { mobile: false, width: 1350, height: 940, deviceScaleFactor: 1, disabled: false },
      });
      const lhr = runnerResult.lhr;
      const a = lhr.audits;
      return {
        requestedUrl: url,
        finalUrl: lhr.finalDisplayedUrl || lhr.finalUrl,
        performance_score: Math.round((lhr.categories.performance.score || 0) * 100),
        fcp_ms: Math.round(a["first-contentful-paint"]?.numericValue || 0),
        lcp_ms: Math.round(a["largest-contentful-paint"]?.numericValue || 0),
        tbt_ms: Math.round(a["total-blocking-time"]?.numericValue || 0),
        cls: Number((a["cumulative-layout-shift"]?.numericValue || 0).toFixed(4)),
        speed_index_ms: Math.round(a["speed-index"]?.numericValue || 0),
        tti_ms: Math.round(a["interactive"]?.numericValue || 0),
        total_byte_weight_kb: Number(((a["total-byte-weight"]?.numericValue || 0) / 1024).toFixed(1)),
      };
    };

    // 1. Public Home page (3 runs)
    const homeRuns = [];
    for (let i = 0; i < 3; i++) {
      const r = await auditOne(`${FRONTEND_URL}/`, false);
      homeRuns.push(r);
      console.log(`[Lighthouse / #${i + 1}] score=${r.performance_score} FCP=${r.fcp_ms}ms LCP=${r.lcp_ms}ms TBT=${r.tbt_ms}ms CLS=${r.cls}`);
    }
    results.home = summarizeLhRuns(homeRuns);

    // 2. Sign in on this persistent Chrome profile so authenticated pages can be audited
    const page = ctx.pages()[0] || (await ctx.newPage());
    const signedIn = await signInWithTicket(page, LH_TICKET);
    console.log("[Lighthouse Auth] signedIn=", signedIn, "url=", page.url());

    if (signedIn) {
      const authPages = [
        ["dashboard", `${FRONTEND_URL}/dashboard`],
        ["problems", `${FRONTEND_URL}/problems`],
        ["problem_two_sum", `${FRONTEND_URL}/problem/two-sum`],
      ];
      if (lighthouseSessionId) {
        authPages.push(["session", `${FRONTEND_URL}/session/${lighthouseSessionId}`]);
      }

      for (const [key, url] of authPages) {
        const runs = [];
        for (let i = 0; i < 3; i++) {
          const r = await auditOne(url, true);
          runs.push(r);
          console.log(`[Lighthouse ${key} #${i + 1}] final=${new URL(r.finalUrl).pathname} score=${r.performance_score} FCP=${r.fcp_ms}ms LCP=${r.lcp_ms}ms TBT=${r.tbt_ms}ms CLS=${r.cls}`);
        }
        results[key] = summarizeLhRuns(runs);
      }
    } else {
      results.auth_error = "Failed to authenticate persistent Chrome profile for Lighthouse";
    }
  } finally {
    await ctx.close();
    fs.rmSync(userDataDir, { recursive: true, force: true });
  }
  return results;
}

async function main() {
  const pw = await runPlaywrightSmokeAndRealtime();
  const lh = await runLighthouseAudits(pw.lighthouseSessionId);

  const out = {
    timestamp: new Date().toISOString(),
    playwright_smoke: pw.smokeResults,
    playwright_page_timings: pw.pageTimings,
    realtime_video_chat: pw.realtimeMetrics,
    lighthouse: lh,
  };
  const outPath = path.join(RESULTS_DIR, "frontend_and_realtime.json");
  fs.writeFileSync(outPath, JSON.stringify(out, null, 2));
  console.log("Saved frontend & realtime results ->", outPath);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
