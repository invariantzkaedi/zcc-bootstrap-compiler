// ZKAEDI AETHER v5.0 ("ATHANASIA OMEGA") — Zero-CDN ATHANASIA Observatory (Rule EF-7 Compliant)
export const ATHANASIA_HTML = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ZKAEDI AETHER v5.0 — ATHANASIA Ω Observatory</title>
<style>
:root{--bg:#050810;--panel:#0b1220;--panel2:#111a2c;--border:#1d2b44;--fg:#e8eef8;--muted:#8899b5;--accent:#38bdf8;--emerald:#34d399;--amber:#fbbf24;--rose:#fb7185;--violet:#a78bfa;}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:var(--bg);color:var(--fg);font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;font-size:13px;line-height:1.45}
.bg-grid{position:fixed;inset:0;pointer-events:none !important;z-index:1;background-image:radial-gradient(rgba(56,189,248,0.08) 1px,transparent 1px);background-size:28px 28px}
.shell{position:relative;z-index:1000;pointer-events:auto;max-width:1460px;margin:0 auto;padding:18px 20px 44px}
.hdr{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;background:linear-gradient(135deg,#0b1324,#121c33);border:1px solid var(--border);border-radius:12px;padding:16px 20px;margin-bottom:14px}
.title{font-size:18px;font-weight:700;letter-spacing:0.04em;color:#f8fafc}
.sub{color:var(--muted);font-size:12px;margin-top:3px}
.pills{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.pill{background:var(--panel2);border:1px solid var(--border);border-radius:999px;padding:4px 10px;font-size:11px;color:var(--fg);white-space:nowrap}
.pill.ok{border-color:rgba(52,211,153,0.45);color:var(--emerald)}
.pill.warn{border-color:rgba(251,191,36,0.45);color:var(--amber)}
.pill.bad{border-color:rgba(251,113,133,0.55);color:var(--rose)}
.controls{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
button,select,textarea,input{font-family:inherit;font-size:12px;user-select:auto}
button{background:#13233d;color:#e0f2fe;border:1px solid #2b4c7e;border-radius:8px;padding:8px 13px;cursor:pointer;font-weight:600}
button:hover{background:#1b3358;border-color:var(--accent)}
button.primary{background:#0284c7;border-color:#38bdf8;color:#fff}
button.danger{background:#3b1422;border-color:#fb7185;color:#fecdd3}
select,textarea{background:#080d17;color:var(--fg);border:1px solid var(--border);border-radius:8px;padding:7px 10px}
.grid{display:grid;grid-template-columns:repeat(12,1fr);gap:16px}
.card{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:14px 16px;overflow:hidden}
.col-12{grid-column:span 12}.col-7{grid-column:span 7}.col-6{grid-column:span 6}.col-5{grid-column:span 5}.col-4{grid-column:span 4}
@media(max-width:1024px){.col-7,.col-6,.col-5,.col-4{grid-column:span 12}}
.card h2{margin:0 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:0.06em;color:var(--accent);display:flex;justify-content:space-between;align-items:center}
table{width:100%;border-collapse:collapse;font-size:11.5px}
th,td{padding:6px 8px;border-bottom:1px solid #19243a;text-align:left}
th{color:var(--muted);font-weight:600;background:#09101b}
.mono{font-family:inherit;word-break:break-all}
canvas{display:block;width:100%;height:auto;background:#060a12;border:1px solid #1b2840;border-radius:8px}
pre{background:#060a12;border:1px solid #1b2840;border-radius:8px;padding:10px;overflow:auto;max-height:230px;margin:8px 0 0;font-size:11px;color:#cbd5e1}
svg.dag{width:100%;height:145px;background:#060a12;border:1px solid #1b2840;border-radius:8px;display:block}
.note{font-size:11px;color:var(--muted);margin-top:6px}
</style>
</head>
<body>
<div class="bg-grid"></div>
<div class="shell">
  <div class="hdr">
    <div>
      <div class="title">ZKAEDI AETHER v5.0 — ATHANASIA Ω OBSERVATORY</div>
      <div class="sub">AUTOGENESIS Reproducible C99-&gt;WASM32 · METRON II Deterministic Budgets · SPHRAGIS II Strict Pinned Trust · Zero CDN</div>
    </div>
    <div class="pills">
      <span class="pill" id="genealogyPill">Genealogy: loading</span>
      <span class="pill" id="trustPill">Trust: loading</span>
      <span class="pill" id="metronPill">LinearMem: 256 KiB</span>
      <span class="pill" id="cacheTelemetryPill">Cache: 0/0 (0 B cached)</span>
      <span class="pill warn" id="parityStatusPill">17-Kernel Duel: pending</span>
    </div>
  </div>

  <div class="controls">
    <button class="primary" id="runQualifyBtn" onclick="runFullQualifyDuel()">Run 17-Kernel Edge vs Browser Duel</button>
    <button id="refreshLabsBtn" onclick="renderScientificLabs()">Refresh Scientific Labs</button>
    <select id="fractalModeSelect" onchange="renderScientificLabs()">
      <option value="mandelbrot">Lab A: CHRYSOPOEIA Mandelbrot</option>
      <option value="tesseract">Lab A: TESSERACT 4D Quat Julia</option>
    </select>
    <span class="pill" id="uiErrorPill">Console Errors: 0</span>
  </div>

  <div class="grid">
    <div class="card col-7">
      <h2><span>17-Kernel Parity &amp; KAIROS Dispatch</span><span class="note">Bit-identical across Edge + Browser</span></h2>
      <div style="overflow:auto;max-height:380px">
        <table>
          <thead><tr><th>Kernel</th><th>KAIROS</th><th>Browser SHA-256</th><th>Edge SHA-256</th><th>Edge ms (Sc / SIMD)</th><th>Ratio</th><th>Parity</th></tr></thead>
          <tbody id="parityTableBody"></tbody>
        </table>
      </div>
    </div>

    <div class="card col-5">
      <h2><span>SIMD vs Scalar Speedup &amp; METRON II Memory</span><span class="note">Green: SIMD128 · Blue: Scalar</span></h2>
      <canvas id="speedupCanvas" width="460" height="340"></canvas>
      <div class="note" id="resourceNote">WASM instance linear memory is fixed at 262,144 B (4 pages); per-kernel working sets &amp; ops are bounded independently via METRON II.</div>
    </div>

    <div class="card col-7">
      <h2><span>PANTODYNAMIS + CHRONOS III Composable DAG</span><span class="note">Pre-flight + post-binding METRON II budgets</span></h2>
      <div class="controls" style="margin-bottom:8px">
        <select id="dagTemplateSelect" onchange="loadSelectedDagTemplate()"></select>
        <button class="primary" id="runDagBtn" onclick="executeDagFromEditor()">Execute Composable DAG</button>
        <button id="replayDagBtn" onclick="replayLastDag()">Replay &amp; Verify Determinism</button>
        <button id="injectCycleBtn" onclick="injectDagCycleTest()">Test Cycle (400)</button>
        <button id="injectBudgetBtn" onclick="injectDagBudgetTest()">Test Post-Bind Budget (422)</button>
      </div>
      <svg id="dagSvg" class="dag" viewBox="0 0 680 145"></svg>
      <textarea id="dagJsonInput" rows="7" style="width:100%;margin-top:8px"></textarea>
      <pre id="dagResultOut">Ready. Select a template and click Execute Composable DAG.</pre>
    </div>

    <div class="card col-5">
      <h2><span>SPHRAGIS II External Trust &amp; Merkle Verifier</span><span class="pill" id="receiptVerifyStatus">Idle</span></h2>
      <div class="controls" style="margin-bottom:8px">
        <button class="primary" id="verifyReceiptBtn" onclick="verifyCurrentReceipt()">Verify ES256 + Merkle Offline</button>
        <button class="danger" id="tamperReceiptBtn" onclick="tamperReceiptProof()">Tamper Byte (Fail-Closed)</button>
        <button id="downloadReceiptBtn" onclick="downloadCurrentReceipt()">Download Receipt JSON</button>
      </div>
      <textarea id="receiptJsonInput" rows="11" style="width:100%"></textarea>
      <pre id="receiptVerifyLog">Execute a DAG to verify signature chain, METRON II resource fields &amp; Merkle inclusion proofs.</pre>
    </div>

    <div class="card col-4">
      <h2><span>Fractal Viewport (WASM32 Live)</span><span class="note" id="mandelStats">32x32</span></h2>
      <canvas id="mandelCanvas" width="400" height="220"></canvas>
    </div>

    <div class="card col-4">
      <h2><span>FDTD Wave + Radix-2 FFT Spectrum</span><span class="note" id="physisStats">64-pt</span></h2>
      <canvas id="physisCanvas" width="400" height="220"></canvas>
    </div>

    <div class="card col-4">
      <h2><span>APODEIXIS Interval Enclosure Bands</span><span class="note" id="precisionStats">Deg-4 [lo, hi]</span></h2>
      <canvas id="precisionCanvas" width="400" height="220"></canvas>
    </div>
  </div>
</div>

<script>
var BOOT_META = __AETHER_V5_BOOT_META__;
var _wasmCache = { scalar: null, simd128: null };
var _lastDagBundle = null;
var _uiErrors = 0;
var _btnTs = {};
function _shouldRunAction(key) {
  var now = performance.now();
  if (_btnTs[key] && (now - _btnTs[key]) < 80) return false;
  _btnTs[key] = now;
  return true;
}

window.addEventListener("error", function () {
  _uiErrors += 1;
  var el = document.getElementById("uiErrorPill");
  if (el) el.textContent = "Console Errors: " + _uiErrors;
});

function canonicalJson(v) {
  if (v === null || typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) {
    var items = [];
    for (var i = 0; i < v.length; i++) items.push(canonicalJson(v[i]));
    return "[" + items.join(",") + "]";
  }
  var keys = Object.keys(v).sort();
  var parts = [];
  for (var j = 0; j < keys.length; j++) parts.push(JSON.stringify(keys[j]) + ":" + canonicalJson(v[keys[j]]));
  return "{" + parts.join(",") + "}";
}

function bytesToHex(bytes) {
  var out = "";
  for (var i = 0; i < bytes.length; i++) out += bytes[i].toString(16).padStart(2, "0");
  return out;
}

function b64uToBytes(b64u) {
  var pad = (4 - (b64u.length % 4)) % 4;
  var b64 = b64u.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat(pad);
  var bin = atob(b64);
  var out = new Uint8Array(bin.length);
  for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

async function sha256Hex(bytes) {
  return bytesToHex(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)));
}

async function sha256Text(str) {
  return sha256Hex(new TextEncoder().encode(str));
}

async function loadBrowserWasm(mode) {
  if (_wasmCache[mode]) return _wasmCache[mode];
  var url = mode === "simd128" ? "/wasm/aether_v5_simd128.wasm" : "/wasm/aether_v5_scalar.wasm";
  var resp = await fetch(url);
  var buf = await resp.arrayBuffer();
  var inst = await WebAssembly.instantiate(buf, {});
  _wasmCache[mode] = inst.instance.exports;
  return _wasmCache[mode];
}

function runBrowserKernelSha(exp, kname) {
  exp.aether_init_fixtures(1337);
  var mem = exp.memory, u8 = null;
  if (kname === "vec_fma_like_f32") { exp.aether_vec_fma_like_f32(1024); u8 = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 4096).slice(); }
  else if (kname === "dot_i16_s") { var dv = exp.aether_dot_i16_s(1024) >>> 0; u8 = new Uint8Array([dv & 255, (dv >>> 8) & 255, (dv >>> 16) & 255, (dv >>> 24) & 255]); }
  else if (kname === "fnv1a_hash32") { var fv = exp.aether_fnv1a_hash32(1024) >>> 0; u8 = new Uint8Array([fv & 255, (fv >>> 8) & 255, (fv >>> 16) & 255, (fv >>> 24) & 255]); }
  else if (kname === "mandelbrot_tile") { exp.aether_mandelbrot_tile(32, 32, 64); u8 = new Uint8Array(mem.buffer, exp.aether_buf_mandel() >>> 0, 4096).slice(); }
  else if (kname === "hamiltonian_step") { exp.aether_hamiltonian_step(256, 32); u8 = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 1024).slice(); }
  else if (kname === "anima_micro_step") { var acc = 1337; for (var i = 0; i < 10000; i++) acc = exp.aether_anima_micro_step(acc >>> 0, i >>> 0) >>> 0; u8 = new Uint8Array([acc & 255, (acc >>> 8) & 255, (acc >>> 16) & 255, (acc >>> 24) & 255]); }
  else if (kname === "sha256_bytes") { exp.aether_sha256_bytes(1024); u8 = new Uint8Array(mem.buffer, exp.aether_buf_sha256() >>> 0, 32).slice(); }
  else if (kname === "julia_tile") { exp.aether_julia_tile(32, 32, 64); u8 = new Uint8Array(mem.buffer, exp.aether_buf_mandel() >>> 0, 4096).slice(); }
  else if (kname === "wave_1d_step") { exp.aether_wave_1d_step(256, 32); u8 = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 1024).slice(); }
  else if (kname === "nbody_2d_step") { exp.aether_nbody_2d_step(16, 16); u8 = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 256).slice(); }
  else if (kname === "voronoi_field") { exp.aether_voronoi_field(32, 32, 12, 1337); u8 = new Uint8Array(mem.buffer, exp.aether_buf_mandel() >>> 0, 4096).slice(); }
  else if (kname === "fft_1d") { exp.aether_fft_preset(64, 0); exp.aether_fft_1d(64, 0); u8 = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 512).slice(); }
  else if (kname === "matmul_tiled_f32") { exp.aether_matmul_tiled_f32(16); u8 = new Uint8Array(mem.buffer, exp.aether_buf_mat_c() >>> 0, 1024).slice(); }
  else if (kname === "gemm_i8") { exp.aether_gemm_i8(16); u8 = new Uint8Array(mem.buffer, exp.aether_buf_i32_c() >>> 0, 1024).slice(); }
  else if (kname === "interval_poly_f32") { exp.aether_interval_poly_f32(128, 4); u8 = new Uint8Array(mem.buffer, exp.aether_buf_out() >>> 0, 1024).slice(); }
  else if (kname === "quat_julia_tile") { exp.aether_quat_julia_tile(32, 32, 48); u8 = new Uint8Array(mem.buffer, exp.aether_buf_mandel() >>> 0, 4096).slice(); }
  else if (kname === "monte_carlo_sim") { exp.aether_monte_carlo_sim(256, 1337); u8 = new Uint8Array(mem.buffer, exp.aether_buf_mc_out() >>> 0, 32).slice(); }
  return sha256Hex(u8);
}

function drawSpeedupChart(comp) {
  var c = document.getElementById("speedupCanvas");
  if (!c || c.width < 50 || c.height < 50) return;
  var ctx = c.getContext("2d");
  ctx.clearRect(0, 0, c.width, c.height);
  var keys = Object.keys(comp);
  var padL = 132, padR = 54, top = 12, rowH = Math.max(16, Math.floor((c.height - 20) / Math.max(1, keys.length)));
  ctx.font = "10.5px monospace";
  for (var i = 0; i < keys.length; i++) {
    var k = keys[i], r = comp[k].speedup_simd_over_scalar || 1.0;
    var kMode = (BOOT_META.kairos && BOOT_META.kairos[k] && BOOT_META.kairos[k].recommended_mode) || (r > 1.05 ? "simd128" : "scalar");
    var y = top + i * rowH;
    ctx.fillStyle = "#94a3b8";
    ctx.fillText(k.slice(0, 18), 6, y + 11);
    var avail = c.width - padL - padR;
    var w = Math.max(4, Math.min(avail, Math.round((r / 3.5) * avail)));
    ctx.fillStyle = kMode === "simd128" ? "#34d399" : "#38bdf8";
    ctx.fillRect(padL, y + 2, w, Math.max(8, rowH - 6));
    ctx.fillStyle = "#e2e8f0";
    ctx.fillText(r.toFixed(2) + "x [" + (kMode === "simd128" ? "SIMD" : "SCAL") + "]", padL + w + 5, y + 11);
  }
}

async function runFullQualifyDuel() {
  if (!_shouldRunAction("qualify")) return;
  var pill = document.getElementById("parityStatusPill");
  if (pill) { pill.textContent = "17-Kernel Duel: running..."; pill.className = "pill warn"; }
  try {
    var edgeResp = await fetch("/qualify");
    var edge = await edgeResp.json();
    var brExp = await loadBrowserWasm("scalar");
    var tbody = document.getElementById("parityTableBody");
    tbody.innerHTML = "";
    var matches = 0, genomes = BOOT_META.genomes || [];
    for (var i = 0; i < genomes.length; i++) {
      var k = genomes[i].kernel;
      var brSha = await runBrowserKernelSha(brExp, k);
      var ec = edge.comparison && edge.comparison[k] ? edge.comparison[k] : {};
      var ok = brSha === ec.scalar_sha256 && brSha === ec.simd128_sha256;
      if (ok) matches += 1;
      var kMode = (BOOT_META.kairos && BOOT_META.kairos[k] && BOOT_META.kairos[k].recommended_mode) || "scalar";
      var tr = document.createElement("tr");
      tr.innerHTML = "<td><b>" + k + "</b></td><td>" + kMode + "</td><td class='mono'>" + brSha.slice(0, 10) + "</td><td class='mono'>" + String(ec.simd128_sha256 || "").slice(0, 10) + "</td><td>" + Number(ec.scalar_wall_ms || 0).toFixed(2) + " / " + Number(ec.simd128_wall_ms || 0).toFixed(2) + "</td><td>" + Number(ec.speedup_simd_over_scalar || 1).toFixed(2) + "x</td><td style='color:" + (ok ? "#34d399" : "#fb7185") + "'><b>" + (ok ? "MATCH" : "DIFF") + "</b></td>";
      tbody.appendChild(tr);
    }
    if (edge.comparison) drawSpeedupChart(edge.comparison);
    if (pill) {
      pill.textContent = "17-Kernel Duel: " + matches + "/" + genomes.length + " MATCH";
      pill.className = matches === genomes.length ? "pill ok" : "pill bad";
    }
  } catch (err) {
    if (pill) { pill.textContent = "Duel Error: " + err.message; pill.className = "pill bad"; }
  }
}

function drawDagTopology(spec, stageReports) {
  var svg = document.getElementById("dagSvg");
  if (!svg) return;
  var stages = (spec && spec.stages) || [];
  if (!stages.length) { svg.innerHTML = ""; return; }
  var repMap = {};
  if (Array.isArray(stageReports)) for (var r = 0; r < stageReports.length; r++) repMap[stageReports[r].id] = stageReports[r];
  var coords = {}, n = stages.length, stepX = Math.max(130, Math.floor(620 / Math.max(1, n))), html = "";
  for (var i = 0; i < n; i++) coords[stages[i].id] = { x: 40 + i * stepX, y: 42 + (i % 2) * 30 };
  for (var j = 0; j < n; j++) {
    var st = stages[j];
    var deps = Array.isArray(st.depends_on) ? st.depends_on.slice() : [];
    if (st.input_from && st.input_from.stage && deps.indexOf(st.input_from.stage) === -1) deps.push(st.input_from.stage);
    for (var d = 0; d < deps.length; d++) {
      var p0 = coords[deps[d]], p1 = coords[st.id];
      if (p0 && p1) html += "<line x1='" + (p0.x + 100) + "' y1='" + (p0.y + 20) + "' x2='" + p1.x + "' y2='" + (p1.y + 20) + "' stroke='#38bdf8' stroke-width='2' />";
    }
  }
  for (var k = 0; k < n; k++) {
    var s = stages[k], pos = coords[s.id], rep = repMap[s.id];
    var stroke = rep ? (rep.cache_status === "HIT" ? "#fbbf24" : "#34d399") : "#2b4c7e";
    var badge = rep ? (rep.mode + " · " + rep.cache_status) : (s.kernel || "");
    html += "<rect x='" + pos.x + "' y='" + pos.y + "' rx='8' width='112' height='42' fill='#0f192d' stroke='" + stroke + "' stroke-width='1.5'/>";
    html += "<text x='" + (pos.x + 8) + "' y='" + (pos.y + 16) + "' fill='#f8fafc' font-size='11' font-family='monospace'>" + s.id + "</text>";
    html += "<text x='" + (pos.x + 8) + "' y='" + (pos.y + 32) + "' fill='#94a3b8' font-size='9.5' font-family='monospace'>" + badge.slice(0, 16) + "</text>";
  }
  svg.innerHTML = html;
}

function loadSelectedDagTemplate() {
  var sel = document.getElementById("dagTemplateSelect");
  var tpl = BOOT_META.templates && BOOT_META.templates[sel.value];
  if (tpl) {
    document.getElementById("dagJsonInput").value = JSON.stringify(tpl, null, 2);
    drawDagTopology(tpl, null);
  }
}

function injectDagCycleTest() {
  document.getElementById("dagJsonInput").value = JSON.stringify({ stages: [{ id: "a", kernel: "vec_fma_like_f32", depends_on: ["b"], params: { n: 64 } }, { id: "b", kernel: "fnv1a_hash32", depends_on: ["a"], params: { n: 64 } }] }, null, 2);
  executeDagFromEditor();
}

function injectDagBudgetTest() {
  document.getElementById("dagJsonInput").value = JSON.stringify({
    budget: { max_ops: 22000, max_working_set_bytes: 65536, max_wasm_linear_memory_bytes: 262144 },
    stages: [
      { id: "fma", kernel: "vec_fma_like_f32", params: { n: 1024 } },
      { id: "hash", kernel: "sha256_bytes", depends_on: ["fma"], input_from: { stage: "fma", field: "out_bytes_hex" }, params: {} }
    ]
  }, null, 2);
  executeDagFromEditor();
}

async function refreshTelemetryPill() {
  try {
    var r = await fetch("/v1/telemetry");
    var j = await r.json();
    var t = j.telemetry || {};
    document.getElementById("cacheTelemetryPill").textContent =
      "Cache: " + (t.hits || 0) + " HIT / " + (t.misses || 0) + " MISS (" + (t.cached_memory_bytes || 0) + " B)";
  } catch (e) {}
}

async function executeDagFromEditor() {
  if (!_shouldRunAction("dag")) return;
  var out = document.getElementById("dagResultOut");
  try {
    var spec = JSON.parse(document.getElementById("dagJsonInput").value);
    out.textContent = "Executing composable DAG...";
    var resp = await fetch("/v1/dag", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(spec) });
    var data = await resp.json();
    out.textContent = "HTTP " + resp.status + "\\n" + JSON.stringify(data, null, 2);
    if (resp.ok && data.root_receipt) {
      _lastDagBundle = data;
      drawDagTopology(spec, data.stages);
      document.getElementById("receiptJsonInput").value = JSON.stringify(data, null, 2);
      document.getElementById("metronPill").textContent =
        "WorkSet: " + data.resource_accounting.peak_working_set_bytes + " B | LinearMem: 256 KiB";
      await verifyCurrentReceipt(true);
    }
    await refreshTelemetryPill();
  } catch (err) {
    out.textContent = "DAG Error: " + err.message;
  }
}

async function replayLastDag() {
  if (!_lastDagBundle) return;
  var out = document.getElementById("dagResultOut");
  var resp = await fetch("/v1/dag/replay", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(_lastDagBundle) });
  var data = await resp.json();
  out.textContent = "CHRONOS III REPLAY HTTP " + resp.status + "\\n" + JSON.stringify(data, null, 2);
}

async function verifySingleReceiptClient(receipt, trustRoot) {
  var keys = trustRoot.trusted_keys || [], revoked = trustRoot.revoked_key_ids || [];
  if (revoked.indexOf(receipt.key_id) !== -1) return { ok: false, reason: "Key revoked: " + receipt.key_id };
  var match = null;
  for (var i = 0; i < keys.length; i++) if (keys[i].key_id === receipt.key_id && keys[i].status === "active") match = keys[i];
  if (!match) return { ok: false, reason: "Key not active in trust root: " + receipt.key_id };
  var copy = {}, rk = Object.keys(receipt);
  for (var j = 0; j < rk.length; j++) if (rk[j] !== "signature_b64u" && rk[j] !== "signature_hex" && rk[j] !== "receipt_sha256") copy[rk[j]] = receipt[rk[j]];
  var canon = canonicalJson(copy), calcSha = await sha256Text(canon);
  if (receipt.receipt_sha256 && calcSha !== receipt.receipt_sha256) return { ok: false, reason: "receipt_sha256 mismatch" };
  var cryptoKey = await crypto.subtle.importKey("jwk", match.jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
  var ok = await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, cryptoKey, b64uToBytes(receipt.signature_b64u), new TextEncoder().encode(canon));
  return { ok: ok, reason: ok ? "ES256 signature valid" : "ECDSA signature mismatch" };
}

async function verifyCurrentReceipt(bypassDedup) {
  if (!bypassDedup && !_shouldRunAction("verify")) return;
  var status = document.getElementById("receiptVerifyStatus"), log = document.getElementById("receiptVerifyLog");
  try {
    var payload = JSON.parse(document.getElementById("receiptJsonInput").value), trustRoot = BOOT_META.trust_root;
    if (payload.root_receipt && Array.isArray(payload.stage_receipts) && payload.merkle) {
      var rCheck = await verifySingleReceiptClient(payload.root_receipt, trustRoot);
      var lines = ["root_receipt: " + (rCheck.ok ? "PASS" : "FAIL (" + rCheck.reason + ")")];
      var allOk = rCheck.ok;
      for (var i = 0; i < payload.stage_receipts.length; i++) {
        var sr = payload.stage_receipts[i], sc = await verifySingleReceiptClient(sr, trustRoot), pr = payload.merkle.proofs[i];
        var cur = await sha256Text("AETHER_V5_LEAF:" + sr.receipt_sha256);
        for (var s = 0; s < pr.steps.length; s++) {
          var step = pr.steps[s];
          cur = step.position === "left" ? await sha256Text("AETHER_V5_NODE:" + step.hash + ":" + cur) : await sha256Text("AETHER_V5_NODE:" + cur + ":" + step.hash);
        }
        if (!(cur === payload.root_receipt.merkle_root && sc.ok)) allOk = false;
        lines.push("stage[" + i + "] " + sr.stage_id + ": sig=" + (sc.ok ? "PASS" : "FAIL") + " merkle=" + (cur === payload.root_receipt.merkle_root ? "PASS" : "FAIL"));
      }
      status.textContent = allOk ? "VERIFIED ES256+MERKLE" : "FAILED";
      status.className = allOk ? "pill ok" : "pill bad";
      log.textContent = lines.join("\\n");
      return;
    }
    var single = payload.receipt || payload, res = await verifySingleReceiptClient(single, trustRoot);
    status.textContent = res.ok ? "VERIFIED ES256" : "FAILED";
    status.className = res.ok ? "pill ok" : "pill bad";
    log.textContent = res.reason;
  } catch (err) {
    status.textContent = "ERROR"; status.className = "pill bad"; log.textContent = "Verification error: " + err.message;
  }
}

function tamperReceiptProof() {
  if (!_shouldRunAction("tamper")) return;
  var box = document.getElementById("receiptJsonInput");
  try {
    var obj = JSON.parse(box.value);
    if (obj.root_receipt && obj.root_receipt.final_output_sha256) {
      var h = obj.root_receipt.final_output_sha256;
      obj.root_receipt.final_output_sha256 = (h[0] === "a" ? "b" : "a") + h.slice(1);
    } else if (obj.output_sha256) {
      obj.output_sha256 = (obj.output_sha256[0] === "a" ? "b" : "a") + obj.output_sha256.slice(1);
    }
    box.value = JSON.stringify(obj, null, 2);
    verifyCurrentReceipt(true);
  } catch (e) {}
}

function downloadCurrentReceipt() {
  if (!_shouldRunAction("download")) return;
  try {
    var box = document.getElementById("receiptJsonInput");
    var payload = box && box.value ? box.value : JSON.stringify(_lastDagBundle || {}, null, 2);
    var blob = new Blob([payload], { type: "application/json;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = "aether_v5_receipt.json";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  } catch (e) {}
}

async function renderScientificLabs() {
  try {
    var exp = await loadBrowserWasm("scalar");
    exp.aether_init_fixtures(1337);
    var mc = document.getElementById("mandelCanvas");
    if (mc && mc.width >= 50 && mc.height >= 50) {
      var mctx = mc.getContext("2d"), mode = document.getElementById("fractalModeSelect").value;
      if (mode === "tesseract") exp.aether_quat_julia_tile(32, 32, 48); else exp.aether_mandelbrot_tile(32, 32, 64);
      var grid = new Int32Array(exp.memory.buffer, exp.aether_buf_mandel() >>> 0, 1024), pw = mc.width / 32, ph = mc.height / 32;
      for (var y = 0; y < 32; y++) for (var x = 0; x < 32; x++) {
        var ratio = Math.min(1, grid[y * 32 + x] / 48);
        mctx.fillStyle = "rgb(" + Math.round(25 + ratio * 210) + "," + Math.round(40 + ratio * 160) + "," + Math.round(90 + (1 - ratio) * 140) + ")";
        mctx.fillRect(x * pw, y * ph, Math.ceil(pw), Math.ceil(ph));
      }
      document.getElementById("mandelStats").textContent = mode + " 32x32 live WASM";
    }
    var pc = document.getElementById("physisCanvas");
    if (pc && pc.width >= 50 && pc.height >= 50) {
      var pctx = pc.getContext("2d"); pctx.clearRect(0, 0, pc.width, pc.height);
      exp.aether_fft_preset(64, 0); exp.aether_fft_1d(64, 0);
      var fft = new Float32Array(exp.memory.buffer, exp.aether_buf_out() >>> 0, 128), mags = [], maxM = 0.001;
      for (var k = 0; k < 32; k++) { var mag = Math.hypot(fft[k], fft[64 + k]); mags.push(mag); if (mag > maxM) maxM = mag; }
      var bw = Math.max(4, Math.floor((pc.width - 20) / 32));
      for (var b = 0; b < 32; b++) { var bh = Math.round((mags[b] / maxM) * (pc.height - 30)); pctx.fillStyle = "#38bdf8"; pctx.fillRect(10 + b * bw, pc.height - 14 - bh, Math.max(2, bw - 2), bh); }
      document.getElementById("physisStats").textContent = "peak=" + maxM.toFixed(2);
    }
    var ic = document.getElementById("precisionCanvas");
    if (ic && ic.width >= 50 && ic.height >= 50) {
      var ictx = ic.getContext("2d"); ictx.clearRect(0, 0, ic.width, ic.height);
      exp.aether_interval_poly_f32(64, 4);
      var iv = new Float32Array(exp.memory.buffer, exp.aether_buf_out() >>> 0, 128), minV = 1e9, maxV = -1e9, maxW = 0;
      for (var t = 0; t < 64; t++) { if (iv[t] < minV) minV = iv[t]; if (iv[64 + t] > maxV) maxV = iv[64 + t]; if (iv[64 + t] - iv[t] > maxW) maxW = iv[64 + t] - iv[t]; }
      var span = Math.max(1e-4, maxV - minV), xStep = (ic.width - 20) / 64;
      for (var q = 0; q < 64; q++) {
        var yHi = ic.height - 14 - ((iv[64 + q] - minV) / span) * (ic.height - 28), yLo = ic.height - 14 - ((iv[q] - minV) / span) * (ic.height - 28);
        ictx.fillStyle = "#a78bfa"; ictx.fillRect(10 + q * xStep, yHi, Math.max(2, xStep - 1), Math.max(3, yLo - yHi));
      }
      document.getElementById("precisionStats").textContent = "maxWidth=" + maxW.toExponential(2);
    }
  } catch (err) {
    _uiErrors += 1; document.getElementById("uiErrorPill").textContent = "Console Errors: " + _uiErrors;
  }
}

async function initAthanasia() {
  try {
    var tr = BOOT_META.trust_root || {};
    var gen = tr.genealogy || {};
    document.getElementById("genealogyPill").textContent = "v3->v4->v5 (" + String(gen.v5_outer_manifest_sha256 || "").slice(0, 8) + ")";
    document.getElementById("trustPill").textContent = "Trust: " + (tr.trust_mode || "pinned") + " (" + String(tr.active_key_id || "").slice(0, 10) + ")";
    var sel = document.getElementById("dagTemplateSelect"), tpls = BOOT_META.templates || {}, tkeys = Object.keys(tpls);
    for (var i = 0; i < tkeys.length; i++) { var opt = document.createElement("option"); opt.value = tkeys[i]; opt.textContent = tkeys[i]; sel.appendChild(opt); }
    loadSelectedDagTemplate();
    document.getElementById("runQualifyBtn").addEventListener("click", runFullQualifyDuel);
    document.getElementById("runDagBtn").addEventListener("click", executeDagFromEditor);
    document.getElementById("verifyReceiptBtn").addEventListener("click", verifyCurrentReceipt);
    document.getElementById("tamperReceiptBtn").addEventListener("click", tamperReceiptProof);
    document.getElementById("downloadReceiptBtn").addEventListener("click", downloadCurrentReceipt);
    await refreshTelemetryPill();
    await renderScientificLabs();
    await runFullQualifyDuel();
  } catch (err) {
    _uiErrors += 1; document.getElementById("uiErrorPill").textContent = "Console Errors: " + _uiErrors;
  }
}
window.addEventListener("DOMContentLoaded", initAthanasia);
</script>
</body>
</html>
`;
