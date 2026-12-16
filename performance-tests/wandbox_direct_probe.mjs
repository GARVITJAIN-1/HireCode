import fs from "node:fs";

async function bench() {
  const cases = [
    ["javascript", "nodejs-20.17.0", 'console.log("Hello, HireCode!");'],
    ["python_configured", "cpython-3.12.7", 'print("Hello, HireCode!")'],
    ["python_available_3_12_16", "cpython-3.12.16", 'print("Hello, HireCode!")'],
    ["java", "openjdk-jdk-21+35", 'class Solution { public static void main(String[] args) { System.out.println("Hello, HireCode!"); } }'],
  ];
  const out = {};
  for (const [label, compiler, code] of cases) {
    out[label] = [];
    for (let i = 0; i < 3; i++) {
      const t0 = performance.now();
      try {
        const r = await fetch("https://wandbox.org/api/compile.json", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ compiler, code }),
        });
        const txt = await r.text();
        out[label].push({
          status: r.status,
          ok: r.ok,
          ms: Math.round(performance.now() - t0),
          preview: txt.slice(0, 120),
        });
      } catch (e) {
        out[label].push({ status: 0, ok: false, ms: Math.round(performance.now() - t0), error: e.message });
      }
      await new Promise((res) => setTimeout(res, 1500));
    }
  }
  fs.writeFileSync("performance-tests/results/wandbox_direct_probe.json", JSON.stringify(out, null, 2));
  console.log(JSON.stringify(out, null, 2));
}

bench();
