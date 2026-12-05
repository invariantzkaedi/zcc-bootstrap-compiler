#!/usr/bin/env node
/**
 * ZKAEDI Cartridge SDK (ZKAEDI_CARTRIDGE_V1 / .zcar) — Zero-Dependency Node.js ESM SDK.
 * Provides strict ZIP_STORED verification, raw WASM binary section validator,
 * ES256 manifest verification, and isolated subprocess timeout containment.
 */

import crypto from "node:crypto";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const WASM_PAGE_SIZE = 65536;
export const MAX_WASM_MEMORY_CAP = 64 * 1024 * 1024;
export const MAX_ZCAR_ENTRIES = 64;
export const REQUIRED_ZCAR_ENTRIES = [
  "SHA256SUMS",
  "hybrid_sig.json",
  "kernel.c",
  "kernel.simd.wasm",
  "kernel.wasm",
  "manifest.json",
  "oracle.py",
  "provenance.json",
  "vectors.json",
];

function sha256Hex(buf) {
  return crypto.createHash("sha256").update(buf).digest("hex");
}

export function canonicalJson(val) {
  if (Array.isArray(val)) {
    return "[" + val.map((v) => canonicalJson(v)).join(",") + "]";
  }
  if (val !== null && typeof val === "object") {
    const keys = Object.keys(val).sort();
    return "{" + keys.map((k) => JSON.stringify(k) + ":" + canonicalJson(val[k])).join(",") + "}";
  }
  return JSON.stringify(val);
}

function readUleb128(buf, offset) {
  let result = 0;
  let shift = 0;
  let pos = offset;
  while (pos < buf.length) {
    const b = buf[pos++];
    result |= (b & 0x7f) << shift;
    if ((b & 0x80) === 0) {
      return [result >>> 0, pos];
    }
    shift += 7;
    if (shift > 35) {
      throw new Error("Overlong ULEB128 integer");
    }
  }
  throw new Error("Truncated ULEB128 integer");
}

function readWasmName(buf, offset) {
  const [len, start] = readUleb128(buf, offset);
  const end = start + len;
  if (end > buf.length) {
    throw new Error("Truncated WASM UTF-8 name");
  }
  return [buf.subarray(start, end).toString("utf8"), end];
}

export function parseWasmSections(wasmBytes, { maxMemoryBytes = 16 * 1024 * 1024, allowImports = false, requiredExports = [] } = {}) {
  const buf = Buffer.isBuffer(wasmBytes) ? wasmBytes : Buffer.from(wasmBytes);
  if (
    buf.length < 8 ||
    buf[0] !== 0x00 ||
    buf[1] !== 0x61 ||
    buf[2] !== 0x73 ||
    buf[3] !== 0x6d ||
    buf[4] !== 0x01 ||
    buf[5] !== 0x00 ||
    buf[6] !== 0x00 ||
    buf[7] !== 0x00
  ) {
    throw new Error("Invalid WASM magic or version");
  }
  let pos = 8;
  const seen = new Set();
  const imports = [];
  const memories = [];
  const exportsMap = {};
  const sectionIds = [];

  while (pos < buf.length) {
    const secId = buf[pos];
    if (secId > 12) {
      throw new Error(`Unknown WASM section id: ${secId}`);
    }
    const [secLen, payloadStart] = readUleb128(buf, pos + 1);
    const payloadEnd = payloadStart + secLen;
    if (payloadEnd > buf.length) {
      throw new Error(`Truncated WASM section ${secId}`);
    }
    if (secId !== 0) {
      if (seen.has(secId)) {
        throw new Error(`Duplicate non-custom WASM section ${secId}`);
      }
      seen.add(secId);
    }
    sectionIds.push(secId);
    const sec = buf.subarray(payloadStart, payloadEnd);

    if (secId === 2) {
      const [cnt, p0] = readUleb128(sec, 0);
      let p = p0;
      for (let i = 0; i < cnt; i++) {
        let modName, fldName;
        [modName, p] = readWasmName(sec, p);
        [fldName, p] = readWasmName(sec, p);
        if (p >= sec.length) throw new Error("Truncated WASM import descriptor");
        const kind = sec[p++];
        if (kind === 0) {
          [, p] = readUleb128(sec, p);
        } else if (kind === 1) {
          p += 1;
          let fl;
          [fl, p] = readUleb128(sec, p);
          [, p] = readUleb128(sec, p);
          if (fl & 1) [, p] = readUleb128(sec, p);
        } else if (kind === 2) {
          let fl;
          [fl, p] = readUleb128(sec, p);
          [, p] = readUleb128(sec, p);
          if (fl & 1) [, p] = readUleb128(sec, p);
        } else if (kind === 3) {
          p += 2;
        } else {
          throw new Error(`Unsupported WASM import kind ${kind}`);
        }
        imports.push({ module: modName, field: fldName, kind });
      }
    } else if (secId === 5) {
      const [cnt, p0] = readUleb128(sec, 0);
      let p = p0;
      for (let i = 0; i < cnt; i++) {
        let fl, initPages, maxPages = null;
        [fl, p] = readUleb128(sec, p);
        [initPages, p] = readUleb128(sec, p);
        if (fl & 1) {
          [maxPages, p] = readUleb128(sec, p);
          if (maxPages < initPages) throw new Error("WASM memory max < initial");
        }
        memories.push({ initPages, maxPages });
      }
    } else if (secId === 7) {
      const [cnt, p0] = readUleb128(sec, 0);
      let p = p0;
      for (let i = 0; i < cnt; i++) {
        let ename, eidx;
        [ename, p] = readWasmName(sec, p);
        if (p >= sec.length) throw new Error("Truncated WASM export descriptor");
        const ekind = sec[p++];
        [eidx, p] = readUleb128(sec, p);
        if (Object.hasOwn(exportsMap, ename)) throw new Error(`Duplicate WASM export: ${ename}`);
        exportsMap[ename] = { kind: ekind, index: eidx };
      }
    }
    pos = payloadEnd;
  }

  if (imports.length > 0 && !allowImports) {
    throw new Error(`Forbidden WASM host import rejected: ${imports[0].module}.${imports[0].field}`);
  }
  if (!Number.isInteger(maxMemoryBytes) || maxMemoryBytes <= 0 || maxMemoryBytes > MAX_WASM_MEMORY_CAP) {
    throw new Error(`Invalid maxMemoryBytes: ${maxMemoryBytes}`);
  }
  const maxPagesAllowed = Math.floor(maxMemoryBytes / WASM_PAGE_SIZE);
  for (const mem of memories) {
    if (mem.initPages > maxPagesAllowed) {
      throw new Error(`WASM initial memory pages (${mem.initPages}) exceed budget (${maxPagesAllowed})`);
    }
    if (mem.maxPages !== null && mem.maxPages > maxPagesAllowed) {
      throw new Error(`WASM max memory pages (${mem.maxPages}) exceed budget (${maxPagesAllowed})`);
    }
  }
  for (const req of requiredExports) {
    if (!Object.hasOwn(exportsMap, req)) {
      throw new Error(`Missing required WASM export: ${req}`);
    }
  }
  return { imports, memories, exports: exportsMap, sectionIds };
}

function validateZipName(name) {
  if (!name || name.includes("\0") || name.includes("\\") || name.startsWith("/") || name.includes(":")) {
    throw new Error(`Unsafe .zcar entry name: ${name}`);
  }
  const segs = name.split("/");
  if (segs.some((s) => s === "" || s === "." || s === "..")) {
    throw new Error(`Path traversal rejected in .zcar: ${name}`);
  }
}

export function parseZipStored(rawBuf) {
  const buf = Buffer.isBuffer(rawBuf) ? rawBuf : Buffer.from(rawBuf);
  let eocdOffset = -1;
  const minOff = Math.max(0, buf.length - 65558);
  for (let i = buf.length - 22; i >= minOff; i--) {
    if (buf.readUInt32LE(i) === 0x06054b50) {
      eocdOffset = i;
      break;
    }
  }
  if (eocdOffset < 0) {
    throw new Error("Invalid ZIP archive: EOCD not found");
  }
  const totalEntries = buf.readUInt16LE(eocdOffset + 10);
  const cdOffset = buf.readUInt32LE(eocdOffset + 16);
  if (totalEntries > MAX_ZCAR_ENTRIES) {
    throw new Error(`Too many .zcar entries: ${totalEntries}`);
  }
  const entries = {};
  let pos = cdOffset;
  let totalUnpacked = 0;

  for (let i = 0; i < totalEntries; i++) {
    if (pos + 46 > buf.length || buf.readUInt32LE(pos) !== 0x02014b50) {
      throw new Error("Invalid ZIP central directory header");
    }
    const compMethod = buf.readUInt16LE(pos + 10);
    const compSize = buf.readUInt32LE(pos + 20);
    const uncompSize = buf.readUInt32LE(pos + 24);
    const nameLen = buf.readUInt16LE(pos + 28);
    const extraLen = buf.readUInt16LE(pos + 30);
    const cmtLen = buf.readUInt16LE(pos + 32);
    const extAttr = buf.readUInt32LE(pos + 38);
    const lfhOffset = buf.readUInt32LE(pos + 42);
    const name = buf.subarray(pos + 46, pos + 46 + nameLen).toString("utf8");
    validateZipName(name);
    if (Object.hasOwn(entries, name)) {
      throw new Error(`Duplicate .zcar entry: ${name}`);
    }
    if (compMethod !== 0 || compSize !== uncompSize) {
      throw new Error(`Non-ZIP_STORED entry rejected: ${name}`);
    }
    if (((extAttr >>> 16) & 0o170000) === 0o120000) {
      throw new Error(`Symlink entry rejected in .zcar: ${name}`);
    }
    if (lfhOffset + 30 > buf.length || buf.readUInt32LE(lfhOffset) !== 0x04034b50) {
      throw new Error(`Invalid local file header for ${name}`);
    }
    const lfhNameLen = buf.readUInt16LE(lfhOffset + 26);
    const lfhExtraLen = buf.readUInt16LE(lfhOffset + 28);
    const dataStart = lfhOffset + 30 + lfhNameLen + lfhExtraLen;
    const dataEnd = dataStart + uncompSize;
    if (dataEnd > buf.length) {
      throw new Error(`Truncated payload for ${name}`);
    }
    totalUnpacked += uncompSize;
    if (totalUnpacked > MAX_ZCAR_MEMORY_CAP) {
      throw new Error("Unpacked .zcar exceeds cap");
    }
    entries[name] = buf.subarray(dataStart, dataEnd);
    pos += 46 + nameLen + extraLen + cmtLen;
  }
  return entries;
}

const MAX_ZCAR_MEMORY_CAP = MAX_WASM_MEMORY_CAP;

export function loadZcarBundle(zcarPath) {
  const rawZip = fs.readFileSync(zcarPath);
  const entries = parseZipStored(rawZip);
  for (const req of REQUIRED_ZCAR_ENTRIES) {
    if (!Object.hasOwn(entries, req)) {
      throw new Error(`Missing required .zcar entry: ${req}`);
    }
  }
  const sumsText = entries["SHA256SUMS"].toString("utf8");
  const sumsMap = {};
  for (const line of sumsText.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const m = line.match(/^([0-9a-f]{64})\s+(.+)$/);
    if (!m) throw new Error(`Malformed SHA256SUMS line: ${line}`);
    const [, h, rel] = m;
    if (Object.hasOwn(sumsMap, rel)) throw new Error(`Duplicate SHA256SUMS line: ${rel}`);
    sumsMap[rel] = h;
  }
  const entryKeys = Object.keys(entries).filter((k) => k !== "SHA256SUMS").sort();
  const sumKeys = Object.keys(sumsMap).sort();
  if (JSON.stringify(entryKeys) !== JSON.stringify(sumKeys)) {
    throw new Error("SHA256SUMS coverage mismatch");
  }
  for (const rel of sumKeys) {
    if (sha256Hex(entries[rel]) !== sumsMap[rel]) {
      throw new Error(`SHA256SUMS mismatch on ${rel}`);
    }
  }
  const manifest = JSON.parse(entries["manifest.json"].toString("utf8"));
  const vectors = JSON.parse(entries["vectors.json"].toString("utf8"));
  const hybridSig = JSON.parse(entries["hybrid_sig.json"].toString("utf8"));
  return { zipSha256: sha256Hex(rawZip), entries, manifest, vectors, hybridSig };
}

export function verifyZcarManifestAndPolicy(bundle, externalAnchor) {
  const { manifest, entries, hybridSig } = bundle;
  if (manifest.schema !== "ZKAEDI_CARTRIDGE_V1") {
    throw new Error(`Unsupported .zcar manifest schema: ${manifest.schema}`);
  }
  const exe = manifest.execution || {};
  if (exe.network !== false || exe.filesystem !== false || JSON.stringify(exe.wasm_imports) !== "[]") {
    throw new Error("Deny-by-default capability policy violated");
  }
  if (!Number.isInteger(exe.max_memory_bytes) || exe.max_memory_bytes <= 0 || exe.max_memory_bytes % WASM_PAGE_SIZE !== 0) {
    throw new Error(`Invalid max_memory_bytes: ${exe.max_memory_bytes}`);
  }
  if (!Number.isInteger(exe.max_runtime_ms) || exe.max_runtime_ms <= 0 || exe.max_runtime_ms > 60000) {
    throw new Error(`Invalid max_runtime_ms: ${exe.max_runtime_ms}`);
  }
  if (manifest.kernel?.wasm_sha256 !== sha256Hex(entries["kernel.wasm"])) {
    throw new Error("kernel.wasm sha256 mismatch vs manifest");
  }
  if (manifest.kernel?.simd_wasm_sha256 !== sha256Hex(entries["kernel.simd.wasm"])) {
    throw new Error("kernel.simd.wasm sha256 mismatch vs manifest");
  }
  if (manifest.qualification?.vectors_sha256 !== sha256Hex(entries["vectors.json"])) {
    throw new Error("vectors.json sha256 mismatch vs manifest");
  }

  // Verify hybrid envelope metadata + ES256 root signatures against external anchor
  if (hybridSig.authority_id !== externalAnchor.authority_id) {
    throw new Error("hybridSig.authority_id mismatch vs anchor");
  }
  if (hybridSig.hybrid_policy !== "REQUIRE_BOTH_ES256_AND_MLDSA65") {
    throw new Error("Policy downgrade rejected");
  }
  const canonManifestSha = sha256Hex(Buffer.from(canonicalJson(manifest), "utf8"));
  if (hybridSig.payload_sha256 !== canonManifestSha) {
    throw new Error("Manifest canonical digest mismatch in hybrid_sig");
  }
  const msgBytes = Buffer.from(
    canonicalJson({
      protocol_version: hybridSig.protocol_version,
      message_type: hybridSig.message_type,
      context: hybridSig.context,
      authority_id: hybridSig.authority_id,
      purpose: hybridSig.purpose,
      payload_sha256: canonManifestSha,
    }),
    "utf8"
  );
  const rawRoots = externalAnchor.roots || {};
  const roots = Array.isArray(rawRoots)
    ? Object.fromEntries(rawRoots.map((r) => [r.root_id, r]))
    : rawRoots;
  let esOkCount = 0;
  const sigList = Array.isArray(hybridSig.signatures) ? hybridSig.signatures : [];
  for (const entry of sigList) {
    const rec = roots[entry.root_id];
    if (!rec || rec.status !== "ACTIVE") continue;
    const jwk = rec.es256_public_jwk || rec.es256_jwk;
    const pubKey = crypto.createPublicKey({ key: jwk, format: "jwk" });
    const sigRaw = Buffer.from(entry.es256_sig_b64u, "base64url");
    if (sigRaw.length !== 64) throw new Error("Invalid ES256 IEEE-P1363 signature length");
    const ok = crypto.verify("sha256", msgBytes, { key: pubKey, dsaEncoding: "ieee-p1363" }, sigRaw);
    if (!ok) throw new Error(`ES256 signature invalid for ${entry.root_id}`);
    if (typeof entry.mldsa65_sig_hex !== "string" || entry.mldsa65_sig_hex.length !== 6618) {
      throw new Error(`Invalid ML-DSA-65 signature hex length for ${entry.root_id}`);
    }
    esOkCount += 1;
  }
  const quorum = Number(externalAnchor.quorum_threshold || 2);
  if (esOkCount < quorum) {
    throw new Error(`Quorum not met: ${esOkCount} < ${quorum}`);
  }

  const reqExports = ["memory", "aether_init_fixtures", "aether_buf_out"];
  parseWasmSections(entries["kernel.wasm"], { maxMemoryBytes: exe.max_memory_bytes, allowImports: false, requiredExports: reqExports });
  parseWasmSections(entries["kernel.simd.wasm"], { maxMemoryBytes: exe.max_memory_bytes, allowImports: false, requiredExports: reqExports });
  return true;
}

export function executeContainedWasm(wasmPath, exportName, { maxMemoryBytes = 16 * 1024 * 1024, maxRuntimeMs = 1000, args = [] } = {}) {
  const wasmBytes = fs.readFileSync(wasmPath);
  const insp = parseWasmSections(wasmBytes, {
    maxMemoryBytes,
    allowImports: false,
    requiredExports: [exportName],
  });
  const selfFile = fileURLToPath(import.meta.url);
  const childOut = execFileSync(
    process.execPath,
    [selfFile, "--worker-exec", path.resolve(wasmPath), exportName, String(maxMemoryBytes), JSON.stringify(args)],
    {
      encoding: "utf8",
      timeout: maxRuntimeMs,
      killSignal: "SIGKILL",
      stdio: ["ignore", "pipe", "pipe"],
    }
  );
  const parsed = JSON.parse(childOut);
  return { ...parsed, sections: insp.sectionIds };
}

function runRawWasmWorker(wasmPath, exportName, maxMemoryBytes, argsJson) {
  const wasmBytes = fs.readFileSync(wasmPath);
  const args = JSON.parse(argsJson);
  const mod = new WebAssembly.Module(wasmBytes);
  const imports = WebAssembly.Module.imports(mod);
  if (imports.length !== 0) {
    throw new Error(`Forbidden WASM host imports (${imports.length})`);
  }
  const inst = new WebAssembly.Instance(mod, {}).exports;
  const fn = inst[exportName];
  if (typeof fn !== "function") {
    throw new Error(`Missing exported function: ${exportName}`);
  }
  const ret = fn(...args);
  const memBytes = inst.memory ? inst.memory.buffer.byteLength : 0;
  if (memBytes > maxMemoryBytes) {
    throw new Error(`Runtime memory growth exceeded budget: ${memBytes} > ${maxMemoryBytes}`);
  }
  return { backend: "node_isolated", return_value: ret ?? null, memory_bytes: memBytes };
}

function runZcarVectors(zcarPath, anchorPath, variant) {
  const bundle = loadZcarBundle(zcarPath);
  const anchor = JSON.parse(fs.readFileSync(anchorPath, "utf8"));
  verifyZcarManifestAndPolicy(bundle, anchor);
  const { manifest, vectors, entries } = bundle;
  const wasmBuf = variant === "simd" ? entries["kernel.simd.wasm"] : entries["kernel.wasm"];
  const mod = new WebAssembly.Module(wasmBuf);
  if (WebAssembly.Module.imports(mod).length !== 0) {
    throw new Error("Non-empty WASM imports rejected");
  }
  const inst = new WebAssembly.Instance(mod, {}).exports;
  const maxMem = manifest.execution.max_memory_bytes;
  if (inst.memory.buffer.byteLength > maxMem) {
    throw new Error("Initial WASM memory exceeds max_memory_bytes");
  }

  if (vectors.kind === "vec_fma") {
    const n = vectors.a_bits.length;
    inst.aether_init_fixtures(1337);
    const aU = new Uint32Array(inst.memory.buffer, inst.aether_buf_a() >>> 0, n);
    const bU = new Uint32Array(inst.memory.buffer, inst.aether_buf_b() >>> 0, n);
    const cU = new Uint32Array(inst.memory.buffer, inst.aether_buf_c() >>> 0, n);
    for (let i = 0; i < n; i++) {
      aU[i] = vectors.a_bits[i] >>> 0;
      bU[i] = vectors.b_bits[i] >>> 0;
      cU[i] = vectors.c_bits[i] >>> 0;
    }
    inst.aether_vec_fma_like_f32(n);
    const outU = Array.from(new Uint32Array(inst.memory.buffer, inst.aether_buf_out() >>> 0, n));
    if (JSON.stringify(outU) !== JSON.stringify(vectors.expected_out_bits)) {
      throw new Error("vec_fma bit-exact parity failure");
    }
    return { backend: `node_${variant}`, kind: "vec_fma", checks: n, verdict: "PASS" };
  }
  if (vectors.kind === "fft_1d") {
    let checks = 0;
    const tol = Number(vectors.max_abs_err);
    for (const c of vectors.cases) {
      const n = c.n;
      inst.aether_init_fixtures(1337);
      const reW = new Float32Array(inst.memory.buffer, inst.aether_buf_fft_re() >>> 0, n);
      const imW = new Float32Array(inst.memory.buffer, inst.aether_buf_fft_im() >>> 0, n);
      for (let i = 0; i < n; i++) {
        reW[i] = c.re_in[i];
        imW[i] = c.im_in[i];
      }
      inst.aether_fft_1d(n, 0);
      const outF = new Float32Array(inst.memory.buffer, inst.aether_buf_out() >>> 0, n * 2);
      for (let i = 0; i < n; i++) {
        if (Math.abs(outF[i] - c.expected_re[i]) > tol || Math.abs(outF[n + i] - c.expected_im[i]) > tol) {
          throw new Error(`fft_1d N=${n} error > ${tol}`);
        }
        checks += 1;
      }
    }
    return { backend: `node_${variant}`, kind: "fft_1d", checks, verdict: "PASS" };
  }
  throw new Error(`Unsupported vectors.kind: ${vectors.kind}`);
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isMain) {
  const flag = process.argv[2];
  if (flag === "--worker-exec") {
    const out = runRawWasmWorker(process.argv[3], process.argv[4], Number(process.argv[5]), process.argv[6] || "[]");
    process.stdout.write(JSON.stringify(out));
  } else if (flag === "--raw-wasm") {
    const out = executeContainedWasm(process.argv[3], process.argv[4], {
      maxMemoryBytes: Number(process.argv[5]),
      maxRuntimeMs: Number(process.argv[6]),
      args: JSON.parse(process.argv[7] || "[]"),
    });
    process.stdout.write(JSON.stringify(out));
  } else if (flag === "--verify-and-run-vectors") {
    const out = runZcarVectors(process.argv[3], process.argv[4], process.argv[5] || "scalar");
    process.stdout.write(JSON.stringify(out));
  } else {
    console.error("Usage: zcar_sdk.mjs [--raw-wasm | --verify-and-run-vectors] ...");
    process.exit(2);
  }
}
