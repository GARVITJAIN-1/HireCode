import fs from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { StreamChat } = require("../backend/node_modules/stream-chat/dist/cjs/index.node.js");

const API_KEY = process.env.STREAM_API_KEY;
const HOST_TOKEN = process.env.HOST_TOKEN;
const CAND_TOKEN = process.env.CAND_TOKEN;
const HOST_ID = process.env.HOST_ID;
const CAND_ID = process.env.CAND_ID;
const CHANNEL_ID = process.env.CHANNEL_ID;

async function main() {
  const hostClient = new StreamChat(API_KEY);
  const candClient = new StreamChat(API_KEY);

  const tConn0 = performance.now();
  await hostClient.connectUser({ id: HOST_ID, name: "Perf Host" }, HOST_TOKEN);
  const hostConnMs = Math.round(performance.now() - tConn0);

  const tConn1 = performance.now();
  await candClient.connectUser({ id: CAND_ID, name: "Perf Cand" }, CAND_TOKEN);
  const candConnMs = Math.round(performance.now() - tConn1);

  const hostChannel = hostClient.channel("messaging", CHANNEL_ID);
  const candChannel = candClient.channel("messaging", CHANNEL_ID);
  await hostChannel.watch();
  await candChannel.watch();

  const latencies = [];

  for (let i = 1; i <= 5; i++) {
    const marker = `perf-chat-h2c-${i}-${Date.now()}`;
    const recvPromise = new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("Timeout waiting for message")), 10000);
      const handler = (event) => {
        if (event.message?.text === marker) {
          clearTimeout(timer);
          candClient.off("message.new", handler);
          resolve(performance.now());
        }
      };
      candClient.on("message.new", handler);
    });
    const tSend = performance.now();
    await hostChannel.sendMessage({ text: marker });
    const tRecv = await recvPromise;
    latencies.push({ direction: "host->cand", seq: i, delivery_ms: Math.round(tRecv - tSend) });
  }

  for (let i = 1; i <= 5; i++) {
    const marker = `perf-chat-c2h-${i}-${Date.now()}`;
    const recvPromise = new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("Timeout waiting for reply")), 10000);
      const handler = (event) => {
        if (event.message?.text === marker) {
          clearTimeout(timer);
          hostClient.off("message.new", handler);
          resolve(performance.now());
        }
      };
      hostClient.on("message.new", handler);
    });
    const tSend = performance.now();
    await candChannel.sendMessage({ text: marker });
    const tRecv = await recvPromise;
    latencies.push({ direction: "cand->host", seq: i, delivery_ms: Math.round(tRecv - tSend) });
  }

  await hostClient.disconnectUser();
  await candClient.disconnectUser();

  const vals = latencies.map((l) => l.delivery_ms).sort((a, b) => a - b);
  const avg = Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(2));
  const med = vals[Math.floor(vals.length / 2)];
  const out = {
    host_connect_ms: hostConnMs,
    cand_connect_ms: candConnMs,
    messages: latencies,
    summary: { count: vals.length, min_ms: vals[0], median_ms: med, avg_ms: avg, max_ms: vals[vals.length - 1] },
  };
  fs.writeFileSync("performance-tests/results/stream_chat_latency.json", JSON.stringify(out, null, 2));
  console.log(JSON.stringify(out, null, 2));
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
