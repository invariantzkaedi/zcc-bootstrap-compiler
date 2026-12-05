import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { chromium } from "playwright-core";

function parseArgs(argv) {
  const out = {
    html: "workers/aether-v5-athanasia/browser_qualify.html",
    scalar: "workers/aether-v5-athanasia/src/wasm/aether_v5_scalar.wasm",
    simd: "workers/aether-v5-athanasia/src/wasm/aether_v5_simd128.wasm",
    iterations: 1000,
    fastIterations: 20000,
    hamilIterations: 2000,
    microIterations: 500000,
    warmup: 100,
    seed: 1337,
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--html" && i + 1 < argv.length) out.html = argv[++i];
    else if (a === "--scalar" && i + 1 < argv.length) out.scalar = argv[++i];
    else if (a === "--simd" && i + 1 < argv.length) out.simd = argv[++i];
    else if (a === "--iterations" && i + 1 < argv.length) out.iterations = Number(argv[++i]);
    else if (a === "--fast-iterations" && i + 1 < argv.length) out.fastIterations = Number(argv[++i]);
    else if (a === "--hamil-iterations" && i + 1 < argv.length) out.hamilIterations = Number(argv[++i]);
    else if (a === "--micro-iterations" && i + 1 < argv.length) out.microIterations = Number(argv[++i]);
    else if (a === "--warmup" && i + 1 < argv.length) out.warmup = Number(argv[++i]);
    else if (a === "--seed" && i + 1 < argv.length) out.seed = Number(argv[++i]);
  }
  return out;
}

function findBrowserExecutable() {
  const candidates = [
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
  ];
  for (const c of candidates) if (fs.existsSync(c)) return c;
  throw new Error("No Chrome or Edge browser executable found on host");
}

async function main() {
  const args = parseArgs(process.argv);
  const htmlBytes = fs.readFileSync(path.resolve(args.html));
  const scalarBytes = fs.readFileSync(path.resolve(args.scalar));
  const simdBytes = fs.readFileSync(path.resolve(args.simd));

  const server = http.createServer((req, res) => {
    const u = (req.url || "/").split("?")[0];
    if (u === "/") { res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }); res.end(htmlBytes); return; }
    if (u === "/wasm/aether_v5_scalar.wasm") { res.writeHead(200, { "Content-Type": "application/wasm" }); res.end(scalarBytes); return; }
    if (u === "/wasm/aether_v5_simd128.wasm") { res.writeHead(200, { "Content-Type": "application/wasm" }); res.end(simdBytes); return; }
    res.writeHead(404); res.end("not found");
  });

  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const addr = server.address();
  const url = `http://127.0.0.1:${addr.port}/?iterations=${args.iterations}&fast_iterations=${args.fastIterations}&hamil_iterations=${args.hamilIterations}&micro_iterations=${args.microIterations}&warmup=${args.warmup}&seed=${args.seed}`;

  const browser = await chromium.launch({
    executablePath: findBrowserExecutable(),
    headless: true,
    args: ["--no-sandbox", "--disable-gpu"],
  });

  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (err) => errors.push(String(err)));
    page.on("console", (msg) => { if (msg.type() === "error") errors.push(msg.text()); });
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(() => window.__AETHER_RESULT__ !== undefined, { timeout: 60000 });
    const result = await page.evaluate(() => window.__AETHER_RESULT__);
    if (!result || result.status !== "PASS") {
      throw new Error(`Browser qualification failed: ${JSON.stringify(result)}`);
    }
    if (errors.length > 0) {
      throw new Error(`Browser console/page errors: ${errors.join("; ")}`);
    }
    console.log(JSON.stringify(result));
  } finally {
    await browser.close();
    await new Promise((resolve) => server.close(resolve));
  }
}

main().catch((err) => { console.error(err); process.exit(1); });
