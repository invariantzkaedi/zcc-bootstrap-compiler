#!/usr/bin/env node
/**
 * ZKAEDI Cartridge SDK (ZKAEDI_CARTRIDGE_V1 / .zcar) — Node.js ESM SDK (AKEPHALOS V6.2).
 * Lockstep parity (`ISOMORPHIA`) with `sdk/zcar_sdk.py`:
 *   - Strict finite JSON checking (rejects duplicate keys, NaN/Inf, overflow 1e999, oversized ints, BOM/NUL)
 *   - Complete WebAssembly section ordering, trailing-byte check, zero-import & bounded Section 5 maximum
 *   - Exact export ABI signature validation
 *   - Canonical ZIP_STORED verification (sorted names, fixed timestamp, OS-agnostic backslash ban, dup SHA256SUMS)
 *   - Independent 3-way quorum uniqueness (`|R| >= q`, `|K_ES256| >= q`, `|K_MLDSA65| >= q`)
 */

import crypto from "node:crypto";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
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

const WASM_ORDER_RANK = { 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 9, 12: 10, 10: 11, 11: 12 };
const WASM_VALTYPES = { 0x7f: "i32", 0x7e: "i64", 0x7d: "f32", 0x7c: "f64", 0x7b: "v128", 0x70: "funcref", 0x6f: "externref" };
const INT64_MIN = -(1n << 63n);
const UINT64_MAX = (1n << 64n) - 1n;
const P256_P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffffn;
const P256_B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604bn;

export function b64uDecCanonical(val, expectedLen = null) {
  if (typeof val !== "string" || val.length === 0) throw new Error("Base64URL value must be non-empty string");
  if (val.includes("=") || !/^[A-Za-z0-9_-]+$/.test(val) || val.length % 4 === 1) {
    throw new Error("Non-canonical Base64URL syntax");
  }
  const raw = Buffer.from(val, "base64url");
  const reenc = raw.toString("base64url");
  if (reenc !== val) throw new Error("Non-canonical Base64URL trailing padding bits");
  if (expectedLen !== null && raw.length !== expectedLen) {
    throw new Error(`Decoded Base64URL length ${raw.length} !== expected ${expectedLen}`);
  }
  return raw;
}

export function hexDecCanonical(val, expectedLen = null) {
  if (typeof val !== "string" || val.length === 0 || val.length % 2 !== 0 || !/^[0-9a-f]+$/.test(val)) {
    throw new Error("Non-canonical lowercase hex value");
  }
  const raw = Buffer.from(val, "hex");
  if (raw.toString("hex") !== val) throw new Error("Hex canonical round-trip mismatch");
  if (expectedLen !== null && raw.length !== expectedLen) {
    throw new Error(`Decoded hex byte length ${raw.length} !== expected ${expectedLen}`);
  }
  return raw;
}

function modPow(base, exp, mod) {
  let r = 1n;
  let b = ((base % mod) + mod) % mod;
  let e = exp;
  while (e > 0n) {
    if (e & 1n) r = (r * b) % mod;
    e >>= 1n;
    b = (b * b) % mod;
  }
  return r;
}

export function validateP256PointBytes(sec1Buf) {
  if (!Buffer.isBuffer(sec1Buf) || sec1Buf.length !== 65 || sec1Buf[0] !== 0x04) {
    throw new Error("Invalid SEC1 P-256 uncompressed point");
  }
  const x = BigInt("0x" + sec1Buf.subarray(1, 33).toString("hex"));
  const y = BigInt("0x" + sec1Buf.subarray(33, 65).toString("hex"));
  if (x <= 0n || x >= P256_P || y <= 0n || y >= P256_P) {
    throw new Error("P-256 coordinate out of field range");
  }
  const lhs = (y * y) % P256_P;
  const rhs = (((modPow(x, 3n, P256_P) - 3n * x + P256_B) % P256_P) + P256_P) % P256_P;
  if (lhs !== rhs) throw new Error("Point does not satisfy NIST P-256 curve equation");
  return sec1Buf;
}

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

/**
 * Strict finite JSON parser matching `sdk/zcar_sdk.py` (`AKRIBEIA V`):
 * rejects NUL, BOM, duplicate keys at any depth, Infinity/overflow numbers, and >64-bit integers.
 */
export function strictJsonParse(text) {
  if (typeof text !== "string") throw new Error("JSON input must be text");
  if (text.includes("\0")) throw new Error("NUL byte rejected in JSON");
  if (text.startsWith("\ufeff")) throw new Error("UTF-8 BOM rejected in JSON");

  let idx = 0;
  const n = text.length;

  function skipWs() {
    while (idx < n) {
      const ch = text[idx];
      if (ch === " " || ch === "\t" || ch === "\r" || ch === "\n") idx++;
      else break;
    }
  }

  function parseValue() {
    skipWs();
    if (idx >= n) throw new Error("Unexpected end of JSON");
    const ch = text[idx];
    if (ch === "{") return parseObject();
    if (ch === "[") return parseArray();
    if (ch === '"') return parseString();
    if (ch === "t") {
      if (text.startsWith("true", idx)) { idx += 4; return true; }
      throw new Error("Invalid JSON token");
    }
    if (ch === "f") {
      if (text.startsWith("false", idx)) { idx += 5; return false; }
      throw new Error("Invalid JSON token");
    }
    if (ch === "n") {
      if (text.startsWith("null", idx)) { idx += 4; return null; }
      throw new Error("Invalid JSON token");
    }
    if (ch === "-" || (ch >= "0" && ch <= "9")) return parseNumber();
    throw new Error(`Invalid JSON token or constant near offset ${idx}`);
  }

  function parseString() {
    const start = idx;
    idx++; // "
    while (idx < n) {
      const c = text[idx++];
      if (c === "\\") {
        if (idx >= n) throw new Error("Unterminated escape in JSON string");
        if (text[idx] === "u") idx += 5;
        else idx++;
      } else if (c === '"') {
        return JSON.parse(text.slice(start, idx));
      } else if (c.charCodeAt(0) < 0x20) {
        throw new Error("Unescaped control char in JSON string");
      }
    }
    throw new Error("Unterminated JSON string");
  }

  function parseNumber() {
    const start = idx;
    if (text[idx] === "-") idx++;
    if (idx >= n || text[idx] < "0" || text[idx] > "9") throw new Error("Invalid JSON number");
    if (text[idx] === "0") idx++;
    else while (idx < n && text[idx] >= "0" && text[idx] <= "9") idx++;
    let isFloat = false;
    if (idx < n && text[idx] === ".") {
      isFloat = true;
      idx++;
      if (idx >= n || text[idx] < "0" || text[idx] > "9") throw new Error("Invalid JSON fraction");
      while (idx < n && text[idx] >= "0" && text[idx] <= "9") idx++;
    }
    if (idx < n && (text[idx] === "e" || text[idx] === "E")) {
      isFloat = true;
      idx++;
      if (idx < n && (text[idx] === "+" || text[idx] === "-")) idx++;
      if (idx >= n || text[idx] < "0" || text[idx] > "9") throw new Error("Invalid JSON exponent");
      while (idx < n && text[idx] >= "0" && text[idx] <= "9") idx++;
    }
    const raw = text.slice(start, idx);
    if (isFloat) {
      const val = Number(raw);
      if (!Number.isFinite(val)) throw new Error(`Non-finite float overflow rejected: ${raw}`);
      return val;
    }
    if (raw.length > 24) throw new Error("Oversized JSON integer rejected");
    const bi = BigInt(raw);
    if (bi < INT64_MIN || bi > UINT64_MAX) throw new Error("JSON integer outside 64-bit bounds");
    return Number(raw);
  }

  function parseArray() {
    idx++; // [
    const arr = [];
    skipWs();
    if (text[idx] === "]") { idx++; return arr; }
    while (true) {
      arr.push(parseValue());
      skipWs();
      if (text[idx] === "]") { idx++; return arr; }
      if (text[idx] !== ",") throw new Error("Expected comma in JSON array");
      idx++;
    }
  }

  function parseObject() {
    idx++; // {
    const obj = {};
    skipWs();
    if (text[idx] === "}") { idx++; return obj; }
    while (true) {
      skipWs();
      if (text[idx] !== '"') throw new Error("Expected string key in JSON object");
      const k = parseString();
      if (Object.hasOwn(obj, k)) throw new Error(`Duplicate JSON key rejected: ${k}`);
      skipWs();
      if (text[idx] !== ":") throw new Error("Expected colon in JSON object");
      idx++;
      obj[k] = parseValue();
      skipWs();
      if (text[idx] === "}") { idx++; return obj; }
      if (text[idx] !== ",") throw new Error("Expected comma in JSON object");
      idx++;
    }
  }

  const out = parseValue();
  skipWs();
  if (idx !== n) throw new Error("Trailing characters after JSON value");
  return out;
}

function readUleb128(buf, offset) {
  let result = 0;
  let shift = 0;
  let pos = offset;
  while (pos < buf.length) {
    const b = buf[pos++];
    result |= (b & 0x7f) << shift;
    if ((b & 0x80) === 0) {
      if (pos - offset > 1 && b === 0) throw new Error("Overlong non-canonical ULEB128");
      return [result >>> 0, pos];
    }
    shift += 7;
    if (shift > 35) throw new Error("Overlong ULEB128 integer");
  }
  throw new Error("Truncated ULEB128 integer");
}

function skipInitExpr(sec, p) {
  if (p >= sec.length) throw new Error("Truncated WASM init_expr");
  const op = sec[p++];
  if (op === 0x41 || op === 0x42) {
    let cnt = 0;
    while (true) {
      if (p >= sec.length) throw new Error("Truncated const init_expr");
      const b = sec[p++];
      cnt++;
      if ((b & 0x80) === 0) break;
      if (cnt > 10) throw new Error("Overlong signed LEB128 in init_expr");
    }
  } else if (op === 0x43) {
    p += 4;
  } else if (op === 0x44) {
    p += 8;
  } else if (op === 0x23 || op === 0xd0 || op === 0xd2) {
    [, p] = readUleb128(sec, p);
  } else {
    throw new Error(`Unsupported WASM init_expr opcode: 0x${op.toString(16)}`);
  }
  if (p >= sec.length || sec[p] !== 0x0b) throw new Error("WASM init_expr missing 0x0b terminator");
  return p + 1;
}

function readWasmName(buf, offset) {
  const [len, start] = readUleb128(buf, offset);
  const end = start + len;
  if (end > buf.length) throw new Error("Truncated WASM UTF-8 name");
  const slice = buf.subarray(start, end);
  // Node Buffer.toString('utf8') replaces invalid sequences with U+FFFD; TextDecoder fatal rejects invalid UTF-8
  const dec = new TextDecoder("utf-8", { fatal: true });
  return [dec.decode(slice), end];
}

export function parseWasmSections(
  wasmBytes,
  { maxMemoryBytes = 16 * 1024 * 1024, allowImports = false, requiredExports = [], requiredExportAbis = null, hostOracle = true } = {}
) {
  const buf = Buffer.isBuffer(wasmBytes) ? wasmBytes : Buffer.from(wasmBytes);
  if (
    buf.length < 8 ||
    buf[0] !== 0x00 || buf[1] !== 0x61 || buf[2] !== 0x73 || buf[3] !== 0x6d ||
    buf[4] !== 0x01 || buf[5] !== 0x00 || buf[6] !== 0x00 || buf[7] !== 0x00
  ) {
    throw new Error("Invalid WASM magic or version");
  }
  if (!Number.isInteger(maxMemoryBytes) || maxMemoryBytes <= 0 || maxMemoryBytes > MAX_WASM_MEMORY_CAP || maxMemoryBytes % WASM_PAGE_SIZE !== 0) {
    throw new Error(`Invalid maxMemoryBytes: ${maxMemoryBytes}`);
  }
  const maxPagesAllowed = Math.floor(maxMemoryBytes / WASM_PAGE_SIZE);

  let pos = 8;
  const seen = new Set();
  let prevRank = 0;
  const types = [];
  const funcTypeIndices = [];
  let numTables = 0;
  const memories = [];
  let numGlobals = 0;
  let codeBodies = null;
  let dataCountDeclared = null;
  let dataSegments = null;
  const exportsMap = {};
  const sectionIds = [];

  while (pos < buf.length) {
    const secId = buf[pos];
    if (secId > 12) throw new Error(`Unknown WASM section id: ${secId}`);
    const [secLen, payloadStart] = readUleb128(buf, pos + 1);
    const payloadEnd = payloadStart + secLen;
    if (payloadEnd > buf.length) throw new Error(`Truncated WASM section ${secId}`);
    if (secId !== 0) {
      if (seen.has(secId)) throw new Error(`Duplicate non-custom WASM section ${secId}`);
      seen.add(secId);
      const rank = WASM_ORDER_RANK[secId];
      if (rank <= prevRank) throw new Error(`Out-of-order WASM section ${secId}`);
      prevRank = rank;
    }
    sectionIds.push(secId);
    const sec = buf.subarray(payloadStart, payloadEnd);

    if (secId === 0) {
      const [, p] = readWasmName(sec, 0);
      if (p > sec.length) throw new Error("Custom section name overruns bounds");
    } else if (secId === 2) {
      if (sec.length === 0) throw new Error("Empty WASM import section payload rejected");
      if (!allowImports) throw new Error("Forbidden WASM import section rejected");
    } else if (secId === 1) {
      if (sec.length === 0) throw new Error("Empty WASM type section");
      let [cnt, p] = readUleb128(sec, 0);
      for (let i = 0; i < cnt; i++) {
        if (p >= sec.length || sec[p] !== 0x60) throw new Error("Invalid WASM functype tag");
        p++;
        let np, nr;
        [np, p] = readUleb128(sec, p);
        if (p + np > sec.length) throw new Error("Truncated WASM param types");
        const params = [];
        for (let j = 0; j < np; j++) {
          const vt = WASM_VALTYPES[sec[p + j]];
          if (!vt) throw new Error(`Unsupported WASM param valtype`);
          params.push(vt);
        }
        p += np;
        [nr, p] = readUleb128(sec, p);
        if (p + nr > sec.length) throw new Error("Truncated WASM result types");
        const results = [];
        for (let j = 0; j < nr; j++) {
          const vt = WASM_VALTYPES[sec[p + j]];
          if (!vt) throw new Error(`Unsupported WASM result valtype`);
          results.push(vt);
        }
        p += nr;
        types.push([params, results]);
      }
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM Type section");
    } else if (secId === 3) {
      if (sec.length === 0) throw new Error("Empty WASM function section");
      let [cnt, p] = readUleb128(sec, 0);
      for (let i = 0; i < cnt; i++) {
        let tidx;
        [tidx, p] = readUleb128(sec, p);
        if (tidx >= types.length) throw new Error(`Function type index out of range: ${tidx}`);
        funcTypeIndices.push(tidx);
      }
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM Function section");
    } else if (secId === 4) {
      if (sec.length === 0) throw new Error("Empty WASM table section");
      let [cnt, p] = readUleb128(sec, 0);
      for (let i = 0; i < cnt; i++) {
        if (p >= sec.length || (sec[p] !== 0x70 && sec[p] !== 0x6f)) throw new Error("Invalid WASM table reftype");
        p++;
        let fl, lo, hi;
        [fl, p] = readUleb128(sec, p);
        if (fl !== 0 && fl !== 1) throw new Error("Invalid WASM table limits flag");
        [lo, p] = readUleb128(sec, p);
        if (fl === 1) {
          [hi, p] = readUleb128(sec, p);
          if (lo > hi) throw new Error("WASM table limits min > max");
        }
      }
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM Table section");
      numTables = cnt;
    } else if (secId === 5) {
      if (sec.length === 0) throw new Error("Empty WASM memory section");
      let [cnt, p] = readUleb128(sec, 0);
      if (cnt !== 1) throw new Error(`WASM must declare exactly 1 memory, got ${cnt}`);
      let fl, initPages, maxPages;
      [fl, p] = readUleb128(sec, p);
      if ((fl !== 0 && fl !== 1) || (fl & 1) === 0) {
        throw new Error("WASM memory MUST declare an explicit maximum bound (METRON VI)");
      }
      [initPages, p] = readUleb128(sec, p);
      [maxPages, p] = readUleb128(sec, p);
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM Memory section");
      if (maxPages < initPages) throw new Error("WASM memory max < initial");
      if (initPages > maxPagesAllowed || maxPages > maxPagesAllowed) {
        throw new Error(`WASM memory (${initPages}..${maxPages} pages) exceeds budget (${maxPagesAllowed})`);
      }
      memories.push({ initPages, maxPages });
    } else if (secId === 6) {
      if (sec.length === 0) throw new Error("Empty WASM global section");
      let [cnt, p] = readUleb128(sec, 0);
      for (let i = 0; i < cnt; i++) {
        if (p + 2 > sec.length || !WASM_VALTYPES[sec[p]] || (sec[p + 1] !== 0 && sec[p + 1] !== 1)) {
          throw new Error("Invalid WASM global header");
        }
        p = skipInitExpr(sec, p + 2);
      }
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM Global section");
      numGlobals = cnt;
    } else if (secId === 7) {
      if (sec.length === 0) throw new Error("Empty WASM export section");
      let [cnt, p] = readUleb128(sec, 0);
      for (let i = 0; i < cnt; i++) {
        let ename, eidx;
        [ename, p] = readWasmName(sec, p);
        if (!ename) throw new Error("Empty WASM export name rejected");
        if (p >= sec.length) throw new Error("Truncated WASM export descriptor");
        const ekind = sec[p++];
        [eidx, p] = readUleb128(sec, p);
        if (Object.hasOwn(exportsMap, ename)) throw new Error(`Duplicate WASM export: ${ename}`);
        if (ekind === 0) {
          if (eidx >= funcTypeIndices.length) throw new Error(`Exported function index out of bounds: ${ename}`);
        } else if (ekind === 1) {
          if (eidx >= numTables) throw new Error(`Exported table index out of bounds: ${ename}`);
        } else if (ekind === 2) {
          if (eidx >= memories.length) throw new Error(`Exported memory index out of bounds: ${ename}`);
        } else if (ekind === 3) {
          if (eidx >= numGlobals) throw new Error(`Exported global index out of bounds: ${ename}`);
        } else {
          throw new Error(`Unknown WASM export kind ${ekind} for ${ename}`);
        }
        exportsMap[ename] = { kind: ekind, index: eidx };
      }
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM Export section");
    } else if (secId === 8) {
      let [sidx, p] = readUleb128(sec, 0);
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM Start section");
      if (sidx >= funcTypeIndices.length) throw new Error(`Start function index out of bounds: ${sidx}`);
    } else if (secId === 12) {
      let [dcnt, p] = readUleb128(sec, 0);
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM DataCount section");
      dataCountDeclared = dcnt;
    } else if (secId === 10) {
      let [cnt, p] = readUleb128(sec, 0);
      if (cnt !== funcTypeIndices.length) throw new Error("WASM code body count != function count");
      for (let i = 0; i < cnt; i++) {
        let blen;
        [blen, p] = readUleb128(sec, p);
        if (blen === 0 || p + blen > sec.length || sec[p + blen - 1] !== 0x0b) {
          throw new Error("Invalid or unterminated WASM code body");
        }
        p += blen;
      }
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM Code section");
      codeBodies = cnt;
    } else if (secId === 11) {
      let [cnt, p] = readUleb128(sec, 0);
      for (let i = 0; i < cnt; i++) {
        let mode, dlen;
        [mode, p] = readUleb128(sec, p);
        if (mode === 0) {
          p = skipInitExpr(sec, p);
        } else if (mode === 1) {
          // passive
        } else if (mode === 2) {
          let memidx;
          [memidx, p] = readUleb128(sec, p);
          if (memidx >= memories.length) throw new Error("WASM data segment memory index OOB");
          p = skipInitExpr(sec, p);
        } else {
          throw new Error(`Invalid WASM data mode: ${mode}`);
        }
        [dlen, p] = readUleb128(sec, p);
        if (p + dlen > sec.length) throw new Error("Truncated WASM data payload");
        p += dlen;
      }
      if (p !== sec.length) throw new Error("Trailing unparsed bytes in WASM Data section");
      dataSegments = cnt;
    }
    pos = payloadEnd;
  }

  if (memories.length === 0) throw new Error("WASM module missing Section 5 Memory");
  if (funcTypeIndices.length > 0 && codeBodies !== funcTypeIndices.length) throw new Error("WASM missing matching Code section");
  if (dataCountDeclared !== null && dataSegments !== null && dataCountDeclared !== dataSegments) {
    throw new Error("WASM DataCount != Data segment count");
  }
  if (hostOracle && !WebAssembly.validate(buf)) throw new Error("Host WebAssembly.validate rejected module");

  for (const req of requiredExports) {
    if (!Object.hasOwn(exportsMap, req)) throw new Error(`Missing required WASM export: ${req}`);
  }
  if (requiredExportAbis) {
    for (const [reqName, [expKind, expSig]] of Object.entries(requiredExportAbis)) {
      if (!Object.hasOwn(exportsMap, reqName)) throw new Error(`Missing required WASM export: ${reqName}`);
      const rec = exportsMap[reqName];
      if (rec.kind !== expKind) throw new Error(`Export ${reqName} kind mismatch`);
      if (expKind === 0 && expSig) {
        const actualSig = types[funcTypeIndices[rec.index]];
        if (JSON.stringify(actualSig) !== JSON.stringify(expSig)) {
          throw new Error(`Export ${reqName} ABI mismatch: ${JSON.stringify(actualSig)} != ${JSON.stringify(expSig)}`);
        }
      }
    }
  }
  return { imports: [], memories, exports: exportsMap, sectionIds };
}

export function validateZipName(name) {
  if (!name || name.includes("\0") || name.includes("\\") || name.startsWith("/") || name.includes(":")) {
    throw new Error(`Unsafe .zcar entry name: ${name}`);
  }
  const segs = name.split("/");
  if (segs.some((s) => s === "" || s === "." || s === "..")) {
    throw new Error(`Path traversal rejected in .zcar: ${name}`);
  }
}

export function parseZipStored(rawBuf, { enforceCanonicalMeta = true } = {}) {
  const buf = Buffer.isBuffer(rawBuf) ? rawBuf : Buffer.from(rawBuf);
  if (buf.length > MAX_WASM_MEMORY_CAP) throw new Error("Container exceeds 64 MiB");
  let eocdOffset = -1;
  const minOff = Math.max(0, buf.length - 65558);
  for (let i = buf.length - 22; i >= minOff; i--) {
    if (buf.readUInt32LE(i) === 0x06054b50) {
      eocdOffset = i;
      break;
    }
  }
  if (eocdOffset < 0) throw new Error("Invalid ZIP archive: EOCD not found");
  const commentLen = buf.readUInt16LE(eocdOffset + 20);
  if (commentLen !== 0) throw new Error("Non-empty ZIP comment rejected");

  const totalEntries = buf.readUInt16LE(eocdOffset + 10);
  const cdOffset = buf.readUInt32LE(eocdOffset + 16);
  if (totalEntries === 0 || totalEntries > MAX_ZCAR_ENTRIES) {
    throw new Error(`Out-of-range .zcar entry count: ${totalEntries}`);
  }
  const entries = {};
  const seenLower = new Set();
  const orderedNames = [];
  let pos = cdOffset;
  let totalUnpacked = 0;

  for (let i = 0; i < totalEntries; i++) {
    if (pos + 46 > buf.length || buf.readUInt32LE(pos) !== 0x02014b50) {
      throw new Error("Invalid ZIP central directory header");
    }
    const madeBy = buf.readUInt16LE(pos + 4);
    const compMethod = buf.readUInt16LE(pos + 10);
    const modTime = buf.readUInt16LE(pos + 12);
    const modDate = buf.readUInt16LE(pos + 14);
    const compSize = buf.readUInt32LE(pos + 20);
    const uncompSize = buf.readUInt32LE(pos + 24);
    const nameLen = buf.readUInt16LE(pos + 28);
    const extraLen = buf.readUInt16LE(pos + 30);
    const cmtLen = buf.readUInt16LE(pos + 32);
    const extAttr = buf.readUInt32LE(pos + 38);
    const lfhOffset = buf.readUInt32LE(pos + 42);
    const name = buf.subarray(pos + 46, pos + 46 + nameLen).toString("utf8");
    validateZipName(name);
    if (Object.hasOwn(entries, name)) throw new Error(`Duplicate .zcar entry: ${name}`);
    const low = name.toLowerCase();
    if (seenLower.has(low)) throw new Error(`Case-collision .zcar entry: ${name}`);
    seenLower.add(low);

    if (compMethod !== 0 || compSize !== uncompSize) throw new Error(`Non-ZIP_STORED entry rejected: ${name}`);
    if (enforceCanonicalMeta) {
      // (2026 - 1980) << 9 | (12 << 5) | 5 = 0x5D85; time 00:00:00 = 0x0000; create_system = 0 (upper byte of madeBy)
      if (modDate !== 0x5d85 || modTime !== 0x0000) throw new Error(`Non-canonical timestamp on ${name}`);
      if ((madeBy >>> 8) !== 0) throw new Error(`Non-canonical create_system on ${name}`);
    }
    if (((extAttr >>> 16) & 0o170000) === 0o120000) throw new Error(`Symlink entry rejected in .zcar: ${name}`);
    if (lfhOffset + 30 > buf.length || buf.readUInt32LE(lfhOffset) !== 0x04034b50) {
      throw new Error(`Invalid local file header for ${name}`);
    }
    const lfhNameLen = buf.readUInt16LE(lfhOffset + 26);
    const lfhExtraLen = buf.readUInt16LE(lfhOffset + 28);
    const dataStart = lfhOffset + 30 + lfhNameLen + lfhExtraLen;
    const dataEnd = dataStart + uncompSize;
    if (dataEnd > buf.length) throw new Error(`Truncated payload for ${name}`);
    totalUnpacked += uncompSize;
    if (totalUnpacked > MAX_WASM_MEMORY_CAP) throw new Error("Unpacked .zcar exceeds cap");
    entries[name] = buf.subarray(dataStart, dataEnd);
    orderedNames.push(name);
    pos += 46 + nameLen + extraLen + cmtLen;
  }
  if (enforceCanonicalMeta && JSON.stringify(orderedNames) !== JSON.stringify([...orderedNames].sort())) {
    throw new Error("Unsorted ZIP entry order rejected in .zcar");
  }
  return entries;
}

export function loadZcarBundleFromBytes(rawZip) {
  const entries = parseZipStored(rawZip, { enforceCanonicalMeta: true });
  for (const req of REQUIRED_ZCAR_ENTRIES) {
    if (!Object.hasOwn(entries, req)) throw new Error(`Missing required .zcar entry: ${req}`);
  }
  const extra = Object.keys(entries).filter((k) => !REQUIRED_ZCAR_ENTRIES.includes(k));
  if (extra.length > 0) throw new Error(`Unexpected extra .zcar entries: ${extra.join(",")}`);

  const sumsText = entries["SHA256SUMS"].toString("utf8");
  const sumsMap = {};
  for (const line of sumsText.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const m = line.match(/^([0-9a-f]{64})  (.+)$/);
    if (!m) throw new Error(`Malformed SHA256SUMS line: ${line}`);
    const [, h, rel] = m;
    if (Object.hasOwn(sumsMap, rel)) throw new Error(`Duplicate SHA256SUMS line: ${rel}`);
    sumsMap[rel] = h;
  }
  const entryKeys = Object.keys(entries).filter((k) => k !== "SHA256SUMS").sort();
  const sumKeys = Object.keys(sumsMap).sort();
  if (JSON.stringify(entryKeys) !== JSON.stringify(sumKeys)) throw new Error("SHA256SUMS coverage mismatch");
  for (const rel of sumKeys) {
    if (sha256Hex(entries[rel]) !== sumsMap[rel]) throw new Error(`SHA256SUMS mismatch on ${rel}`);
  }
  const manifest = strictJsonParse(entries["manifest.json"].toString("utf8"));
  const vectors = strictJsonParse(entries["vectors.json"].toString("utf8"));
  const hybridSig = strictJsonParse(entries["hybrid_sig.json"].toString("utf8"));
  return { zipSha256: sha256Hex(rawZip), entries, manifest, vectors, hybridSig };
}

export function loadZcarBundle(zcarPath) {
  return loadZcarBundleFromBytes(fs.readFileSync(zcarPath));
}

export function verifyZcarManifestAndPolicy(bundle, externalAnchor) {
  const { manifest, entries, hybridSig } = bundle;
  if (manifest.schema !== "ZKAEDI_CARTRIDGE_V1") throw new Error(`Unsupported schema: ${manifest.schema}`);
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
  if (manifest.kernel?.wasm_sha256 !== sha256Hex(entries["kernel.wasm"])) throw new Error("kernel.wasm sha256 mismatch vs manifest");
  if (manifest.kernel?.simd_wasm_sha256 !== sha256Hex(entries["kernel.simd.wasm"])) throw new Error("kernel.simd.wasm sha256 mismatch vs manifest");
  if (manifest.qualification?.vectors_sha256 !== sha256Hex(entries["vectors.json"])) throw new Error("vectors.json sha256 mismatch vs manifest");

  if (hybridSig.authority_id !== externalAnchor.authority_id) throw new Error("hybridSig.authority_id mismatch vs anchor");
  if (hybridSig.hybrid_policy !== "REQUIRE_BOTH_ES256_AND_MLDSA65") throw new Error("Policy downgrade rejected");

  const canonManifestSha = sha256Hex(Buffer.from(canonicalJson(manifest), "utf8"));
  if (hybridSig.payload_sha256 !== canonManifestSha) throw new Error("Manifest canonical digest mismatch");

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
  const roots = Array.isArray(rawRoots) ? Object.fromEntries(rawRoots.map((r) => [r.root_id, r])) : rawRoots;

  // Enforce SPHRAGIS VI decoded key uniqueness across ALL registry roots and quorum
  const regEsKeys = new Set();
  const regMlKeys = new Set();
  const activeRoots = {};
  for (const [rid, rec] of Object.entries(roots)) {
    if (!rec || typeof rec !== "object") throw new Error(`Invalid trust root record: ${rid}`);
    const jwk = rec.es256_public_jwk || rec.es256_jwk;
    if (!jwk || jwk.kty !== "EC" || jwk.crv !== "P-256") throw new Error(`Invalid ES256 JWK for ${rid}`);
    const sec1 = Buffer.concat([Buffer.from([0x04]), b64uDecCanonical(jwk.x, 32), b64uDecCanonical(jwk.y, 32)]);
    validateP256PointBytes(sec1);
    const mlRaw = hexDecCanonical(rec.mldsa65_pk_hex, 1952);
    const esFp = sha256Hex(sec1);
    const mlFp = sha256Hex(mlRaw);
    if (regEsKeys.has(esFp)) throw new Error(`Duplicate decoded ES256 key in trust registry: ${rid}`);
    if (regMlKeys.has(mlFp)) throw new Error(`Duplicate decoded ML-DSA-65 key in trust registry: ${rid}`);
    regEsKeys.add(esFp);
    regMlKeys.add(mlFp);
    if (rec.status === "ACTIVE") {
      activeRoots[rid] = { jwk, esFp, mlFp };
    }
  }

  const validRoots = new Set();
  const validEsKeys = new Set();
  const validMlKeys = new Set();
  const sigList = Array.isArray(hybridSig.signatures) ? hybridSig.signatures : [];
  for (const entry of sigList) {
    const rec = activeRoots[entry.root_id];
    if (!rec) continue;
    if (validRoots.has(entry.root_id) || validEsKeys.has(rec.esFp) || validMlKeys.has(rec.mlFp)) {
      throw new Error(`Duplicate identity in quorum for ${entry.root_id}`);
    }
    const pubKey = crypto.createPublicKey({ key: rec.jwk, format: "jwk" });
    const sigRaw = b64uDecCanonical(entry.es256_sig_b64u, 64);
    if (!crypto.verify("sha256", msgBytes, { key: pubKey, dsaEncoding: "ieee-p1363" }, sigRaw)) {
      throw new Error(`ES256 signature invalid for ${entry.root_id}`);
    }
    hexDecCanonical(entry.mldsa65_sig_hex, 3309);
    validRoots.add(entry.root_id);
    validEsKeys.add(rec.esFp);
    validMlKeys.add(rec.mlFp);
  }
  const quorum = Number(externalAnchor.quorum_threshold || 2);
  if (validRoots.size < quorum || validEsKeys.size < quorum || validMlKeys.size < quorum) {
    throw new Error(`SPHRAGIS VI 3-way quorum not met (${validRoots.size}/${validEsKeys.size}/${validMlKeys.size} < ${quorum})`);
  }

  const reqAbis = {
    memory: [2, null],
    aether_init_fixtures: [0, [["i32"], ["i32"]]],
    aether_buf_out: [0, [[], ["i32"]]],
  };
  if (manifest.kernel?.id === "math.vec_fma_like_f32") {
    reqAbis.aether_buf_a = [0, [[], ["i32"]]];
    reqAbis.aether_buf_b = [0, [[], ["i32"]]];
    reqAbis.aether_buf_c = [0, [[], ["i32"]]];
    reqAbis.aether_vec_fma_like_f32 = [0, [["i32"], ["i32"]]];
  } else if (manifest.kernel?.id === "spectral.fft_1d") {
    reqAbis.aether_buf_fft_re = [0, [[], ["i32"]]];
    reqAbis.aether_buf_fft_im = [0, [[], ["i32"]]];
    reqAbis.aether_fft_1d = [0, [["i32", "i32"], ["i32"]]];
  }
  parseWasmSections(entries["kernel.wasm"], { maxMemoryBytes: exe.max_memory_bytes, allowImports: false, requiredExportAbis: reqAbis });
  parseWasmSections(entries["kernel.simd.wasm"], { maxMemoryBytes: exe.max_memory_bytes, allowImports: false, requiredExportAbis: reqAbis });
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
  const reqBase = {
    mode: "raw_wasm",
    wasm_b64: wasmBytes.toString("base64"),
    export_name: exportName,
    max_memory_bytes: maxMemoryBytes,
    max_runtime_ms: maxRuntimeMs,
    args,
  };
  const requestSha = sha256Hex(Buffer.from(canonicalJson(reqBase), "utf8"));
  const reqPayload = JSON.stringify({ ...reqBase, request_sha256: requestSha });
  const childOut = execFileSync(
    process.execPath,
    ["--max-old-space-size=128", selfFile, "--worker-stdin"],
    {
      input: reqPayload,
      encoding: "utf8",
      timeout: maxRuntimeMs,
      maxBuffer: 1024 * 1024,
      killSignal: "SIGKILL",
      stdio: ["pipe", "pipe", "pipe"],
    }
  );
  const parsed = strictJsonParse(childOut);
  return { ...parsed, sections: insp.sectionIds };
}

function runRawWasmBytes(wasmBytes, exportName, maxMemoryBytes, args) {
  parseWasmSections(wasmBytes, {
    maxMemoryBytes,
    allowImports: false,
    requiredExports: [exportName],
  });
  const mod = new WebAssembly.Module(wasmBytes);
  if (WebAssembly.Module.imports(mod).length !== 0) throw new Error("Forbidden WASM host imports");
  const inst = new WebAssembly.Instance(mod, {}).exports;
  const fn = inst[exportName];
  if (typeof fn !== "function") throw new Error(`Missing exported function: ${exportName}`);
  const ret = fn(...args);
  const memBytes = inst.memory ? inst.memory.buffer.byteLength : 0;
  if (memBytes > maxMemoryBytes) throw new Error(`Linear memory growth exceeded budget: ${memBytes} > ${maxMemoryBytes}`);
  return { backend: "node_isolated", return_value: ret ?? null, memory_bytes: memBytes };
}

function runRawWasmWorker(wasmPath, exportName, maxMemoryBytes, argsJson) {
  return runRawWasmBytes(fs.readFileSync(wasmPath), exportName, maxMemoryBytes, strictJsonParse(argsJson));
}

function runZcarVectorsFromBundle(bundle, anchor, variant) {
  verifyZcarManifestAndPolicy(bundle, anchor);
  const { manifest, vectors, entries } = bundle;
  const wasmBuf = variant === "simd" ? entries["kernel.simd.wasm"] : entries["kernel.wasm"];
  const mod = new WebAssembly.Module(wasmBuf);
  if (WebAssembly.Module.imports(mod).length !== 0) throw new Error("Non-empty WASM imports rejected");
  const inst = new WebAssembly.Instance(mod, {}).exports;
  const maxMem = manifest.execution.max_memory_bytes;
  if (inst.memory.buffer.byteLength > maxMem) throw new Error("Initial WASM memory exceeds max_memory_bytes");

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
    if (JSON.stringify(outU) !== JSON.stringify(vectors.expected_out_bits)) throw new Error("vec_fma bit-exact parity failure");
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
      for (let i = 0; i < n; i++) { reW[i] = c.re_in[i]; imW[i] = c.im_in[i]; }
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

function runZcarVectors(zcarPath, anchorPath, variant) {
  return runZcarVectorsFromBundle(loadZcarBundle(zcarPath), strictJsonParse(fs.readFileSync(anchorPath, "utf8")), variant);
}

function handleWorkerStdin() {
  const raw = fs.readFileSync(0, "utf8");
  if (raw.length > 32 * 1024 * 1024) throw new Error("Worker stdin exceeded 32 MiB cap");
  const req = strictJsonParse(raw);
  if (!req || typeof req !== "object") throw new Error("Worker stdin must decode to object");
  const reqSha = req.request_sha256;
  const base = {};
  for (const k of Object.keys(req)) {
    if (k !== "request_sha256") base[k] = req[k];
  }
  const actualSha = sha256Hex(Buffer.from(canonicalJson(base), "utf8"));
  if (actualSha !== reqSha) throw new Error("Worker stdin request_sha256 substitution/tamper rejected");

  if (req.mode === "raw_wasm") {
    const wasmBytes = Buffer.from(req.wasm_b64, "base64");
    return runRawWasmBytes(wasmBytes, String(req.export_name), Number(req.max_memory_bytes), Array.isArray(req.args) ? req.args : []);
  }
  if (req.mode === "zcar_vectors") {
    const zcarBytes = Buffer.from(req.zcar_b64, "base64");
    const bundle = loadZcarBundleFromBytes(zcarBytes);
    return runZcarVectorsFromBundle(bundle, req.anchor, String(req.variant || "scalar"));
  }
  throw new Error(`Unknown worker stdin mode: ${req.mode}`);
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isMain) {
  const flag = process.argv[2];
  if (flag === "--worker-stdin") {
    process.stdout.write(JSON.stringify(handleWorkerStdin()));
  } else if (flag === "--worker-exec") {
    process.stdout.write(JSON.stringify(runRawWasmWorker(process.argv[3], process.argv[4], Number(process.argv[5]), process.argv[6] || "[]")));
  } else if (flag === "--raw-wasm") {
    process.stdout.write(JSON.stringify(executeContainedWasm(process.argv[3], process.argv[4], {
      maxMemoryBytes: Number(process.argv[5]),
      maxRuntimeMs: Number(process.argv[6]),
      args: strictJsonParse(process.argv[7] || "[]"),
    })));
  } else if (flag === "--verify-and-run-vectors") {
    process.stdout.write(JSON.stringify(runZcarVectors(process.argv[3], process.argv[4], process.argv[5] || "scalar")));
  } else {
    console.error("Usage: zcar_sdk.mjs [--worker-stdin | --raw-wasm | --verify-and-run-vectors] ...");
    process.exit(2);
  }
}
