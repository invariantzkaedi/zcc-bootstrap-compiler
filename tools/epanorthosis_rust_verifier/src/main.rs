// Zero-dependency standalone Rust verifier for EPANORTHOSIS OMEGA (ZCC-EF-0 / AF-004 / AF-005 / AF-006).
// Compiles cleanly with `rustc -O -D warnings src/main.rs -o epanorthosis_rust_verifier`.
// Reconciles G01..G16 (frozen HENOSIS), G17..G32 (and G34 if present), raw G13/G31 samples,
// and offline capsule SHA256SUMS + POSIX Merkle root + Ed25519 signature.

use std::collections::{BTreeMap, BTreeSet};
use std::env;
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::Command;

const DOMAIN_SEP: &[u8] = b"ZKAEDI-EPANORTHOSIS-OMEGA-CAPSULE-V1\n";

const K256: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

struct Sha256 {
    state: [u32; 8],
    buf: [u8; 64],
    buf_len: usize,
    total_len: u64,
}

impl Sha256 {
    fn new() -> Self {
        Self {
            state: [
                0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
            ],
            buf: [0u8; 64],
            buf_len: 0,
            total_len: 0,
        }
    }

    fn compress(&mut self, block: &[u8; 64]) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([block[4 * i], block[4 * i + 1], block[4 * i + 2], block[4 * i + 3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut h] = self.state;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = h.wrapping_add(s1).wrapping_add(ch).wrapping_add(K256[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            h = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        self.state[0] = self.state[0].wrapping_add(a);
        self.state[1] = self.state[1].wrapping_add(b);
        self.state[2] = self.state[2].wrapping_add(c);
        self.state[3] = self.state[3].wrapping_add(d);
        self.state[4] = self.state[4].wrapping_add(e);
        self.state[5] = self.state[5].wrapping_add(f);
        self.state[6] = self.state[6].wrapping_add(g);
        self.state[7] = self.state[7].wrapping_add(h);
    }

    fn update(&mut self, data: &[u8]) {
        self.total_len += data.len() as u64;
        let mut idx = 0;
        if self.buf_len > 0 {
            let take = std::cmp::min(64 - self.buf_len, data.len());
            self.buf[self.buf_len..self.buf_len + take].copy_from_slice(&data[..take]);
            self.buf_len += take;
            idx += take;
            if self.buf_len == 64 {
                let blk = self.buf;
                self.compress(&blk);
                self.buf_len = 0;
            }
        }
        while idx + 64 <= data.len() {
            let mut blk = [0u8; 64];
            blk.copy_from_slice(&data[idx..idx + 64]);
            self.compress(&blk);
            idx += 64;
        }
        if idx < data.len() {
            let rem = data.len() - idx;
            self.buf[..rem].copy_from_slice(&data[idx..]);
            self.buf_len = rem;
        }
    }

    fn finalize_hex(mut self) -> String {
        let bit_len = self.total_len * 8;
        self.update(&[0x80]);
        if self.buf_len > 56 {
            let pad = vec![0u8; 64 - self.buf_len];
            self.update(&pad);
        }
        let pad_zero = 56 - self.buf_len;
        if pad_zero > 0 {
            let pad = vec![0u8; pad_zero];
            self.update(&pad);
        }
        let len_bytes = bit_len.to_be_bytes();
        self.buf[56..64].copy_from_slice(&len_bytes);
        let blk = self.buf;
        self.compress(&blk);
        let mut out = String::with_capacity(64);
        for w in self.state {
            out.push_str(&format!("{:08x}", w));
        }
        out
    }
}

fn sha256_bytes(data: &[u8]) -> String {
    let mut h = Sha256::new();
    h.update(data);
    h.finalize_hex()
}

fn sha256_file(path: &Path) -> Result<String, String> {
    let mut f = fs::File::open(path).map_err(|e| format!("open {:?}: {}", path, e))?;
    let mut h = Sha256::new();
    let mut buf = [0u8; 65536];
    loop {
        let n = f.read(&mut buf).map_err(|e| format!("read {:?}: {}", path, e))?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    Ok(h.finalize_hex())
}

#[derive(Clone, Debug)]
enum Json {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<Json>),
    Obj(BTreeMap<String, Json>),
}

impl Json {
    fn as_obj(&self) -> Result<&BTreeMap<String, Json>, String> {
        match self {
            Json::Obj(m) => Ok(m),
            _ => Err("expected JSON object".to_string()),
        }
    }
    fn as_arr(&self) -> Result<&Vec<Json>, String> {
        match self {
            Json::Arr(a) => Ok(a),
            _ => Err("expected JSON array".to_string()),
        }
    }
    fn as_str(&self) -> Result<&str, String> {
        match self {
            Json::Str(s) => Ok(s.as_str()),
            _ => Err("expected JSON string".to_string()),
        }
    }
    fn as_bool(&self) -> Result<bool, String> {
        match self {
            Json::Bool(b) => Ok(*b),
            _ => Err("expected JSON bool".to_string()),
        }
    }
    fn as_f64(&self) -> Result<f64, String> {
        match self {
            Json::Num(v) if v.is_finite() => Ok(*v),
            _ => Err("expected finite JSON number".to_string()),
        }
    }
    fn as_i64(&self) -> Result<i64, String> {
        Ok(self.as_f64()? as i64)
    }
    fn get(&self, k: &str) -> Result<&Json, String> {
        self.as_obj()?.get(k).ok_or_else(|| format!("missing JSON key '{}'", k))
    }
}

struct Parser<'a> {
    b: &'a [u8],
    i: usize,
}

impl<'a> Parser<'a> {
    fn skip_ws(&mut self) {
        while self.i < self.b.len() && matches!(self.b[self.i], b' ' | b'\t' | b'\r' | b'\n') {
            self.i += 1;
        }
    }

    fn parse_val(&mut self) -> Result<Json, String> {
        self.skip_ws();
        if self.i >= self.b.len() {
            return Err("unexpected EOF".to_string());
        }
        match self.b[self.i] {
            b'{' => self.parse_obj(),
            b'[' => self.parse_arr(),
            b'"' => Ok(Json::Str(self.parse_str()?)),
            b't' => {
                if self.b[self.i..].starts_with(b"true") {
                    self.i += 4;
                    Ok(Json::Bool(true))
                } else {
                    Err("invalid token".to_string())
                }
            }
            b'f' => {
                if self.b[self.i..].starts_with(b"false") {
                    self.i += 5;
                    Ok(Json::Bool(false))
                } else {
                    Err("invalid token".to_string())
                }
            }
            b'n' => {
                if self.b[self.i..].starts_with(b"null") {
                    self.i += 4;
                    Ok(Json::Null)
                } else {
                    Err("invalid token".to_string())
                }
            }
            b'-' | b'0'..=b'9' => self.parse_num(),
            c => Err(format!("unexpected byte '{}'", c as char)),
        }
    }

    fn parse_str(&mut self) -> Result<String, String> {
        if self.b.get(self.i) != Some(&b'"') {
            return Err("expected '\"'".to_string());
        }
        self.i += 1;
        let mut s = String::new();
        while self.i < self.b.len() {
            let c = self.b[self.i];
            self.i += 1;
            if c == b'"' {
                return Ok(s);
            }
            if c == b'\\' {
                if self.i >= self.b.len() {
                    return Err("unterminated escape".to_string());
                }
                let e = self.b[self.i];
                self.i += 1;
                match e {
                    b'"' => s.push('"'),
                    b'\\' => s.push('\\'),
                    b'/' => s.push('/'),
                    b'b' => s.push('\u{0008}'),
                    b'f' => s.push('\u{000c}'),
                    b'n' => s.push('\n'),
                    b'r' => s.push('\r'),
                    b't' => s.push('\t'),
                    b'u' => {
                        if self.i + 4 > self.b.len() {
                            return Err("short unicode escape".to_string());
                        }
                        let hex = std::str::from_utf8(&self.b[self.i..self.i + 4]).map_err(|_| "utf8")?;
                        self.i += 4;
                        let cp = u32::from_str_radix(hex, 16).map_err(|_| "hex")?;
                        if (0xD800..=0xDBFF).contains(&cp) {
                            if self.i + 6 <= self.b.len() && &self.b[self.i..self.i + 2] == b"\\u" {
                                let hex2 = std::str::from_utf8(&self.b[self.i + 2..self.i + 6]).map_err(|_| "utf8")?;
                                let cp2 = u32::from_str_radix(hex2, 16).map_err(|_| "hex2")?;
                                if (0xDC00..=0xDFFF).contains(&cp2) {
                                    self.i += 6;
                                    let combined = 0x10000 + (((cp - 0xD800) << 10) | (cp2 - 0xDC00));
                                    s.push(char::from_u32(combined).ok_or("bad surrogate")?);
                                    continue;
                                }
                            }
                            return Err("unpaired surrogate".to_string());
                        }
                        s.push(char::from_u32(cp).ok_or("bad codepoint")?);
                    }
                    _ => return Err("bad escape".to_string()),
                }
            } else {
                let start = self.i - 1;
                let rest = &self.b[start..];
                let ch_str = std::str::from_utf8(rest)
                    .or_else(|e| std::str::from_utf8(&rest[..e.valid_up_to()]))
                    .map_err(|_| "invalid utf8")?;
                let ch = ch_str.chars().next().ok_or("utf8 char")?;
                s.push(ch);
                self.i = start + ch.len_utf8();
            }
        }
        Err("unterminated string".to_string())
    }

    fn parse_num(&mut self) -> Result<Json, String> {
        let start = self.i;
        while self.i < self.b.len() && matches!(self.b[self.i], b'-' | b'+' | b'.' | b'e' | b'E' | b'0'..=b'9') {
            self.i += 1;
        }
        let s = std::str::from_utf8(&self.b[start..self.i]).map_err(|_| "num utf8")?;
        let v: f64 = s.parse().map_err(|_| format!("bad number '{}'", s))?;
        if !v.is_finite() {
            return Err("non-finite JSON number".to_string());
        }
        Ok(Json::Num(v))
    }

    fn parse_arr(&mut self) -> Result<Json, String> {
        self.i += 1;
        let mut out = Vec::new();
        self.skip_ws();
        if self.b.get(self.i) == Some(&b']') {
            self.i += 1;
            return Ok(Json::Arr(out));
        }
        loop {
            out.push(self.parse_val()?);
            self.skip_ws();
            match self.b.get(self.i) {
                Some(&b',') => self.i += 1,
                Some(&b']') => {
                    self.i += 1;
                    return Ok(Json::Arr(out));
                }
                _ => return Err("expected ',' or ']'".to_string()),
            }
        }
    }

    fn parse_obj(&mut self) -> Result<Json, String> {
        self.i += 1;
        let mut out = BTreeMap::new();
        self.skip_ws();
        if self.b.get(self.i) == Some(&b'}') {
            self.i += 1;
            return Ok(Json::Obj(out));
        }
        loop {
            self.skip_ws();
            let k = self.parse_str()?;
            if out.contains_key(&k) {
                return Err(format!("duplicate JSON key '{}'", k));
            }
            self.skip_ws();
            if self.b.get(self.i) != Some(&b':') {
                return Err("expected ':'".to_string());
            }
            self.i += 1;
            let v = self.parse_val()?;
            out.insert(k, v);
            self.skip_ws();
            match self.b.get(self.i) {
                Some(&b',') => self.i += 1,
                Some(&b'}') => {
                    self.i += 1;
                    return Ok(Json::Obj(out));
                }
                _ => return Err("expected ',' or '}'".to_string()),
            }
        }
    }
}

fn parse_json_bytes(data: &[u8]) -> Result<Json, String> {
    let mut p = Parser { b: data, i: 0 };
    let v = p.parse_val()?;
    p.skip_ws();
    if p.i != p.b.len() {
        return Err("trailing data after JSON".to_string());
    }
    Ok(v)
}

fn read_json(path: &Path) -> Result<Json, String> {
    let bytes = fs::read(path).map_err(|e| format!("read {:?}: {}", path, e))?;
    parse_json_bytes(&bytes)
}

const HENOSIS_GATES: &[(&str, &str)] = &[
    ("G01", "G01_BRANCH_AUTHENTICATION.json"),
    ("G02", "G02_PREDECESSOR_SNAPSHOTS.json"),
    ("G03", "G03_FULL_DIFF_ENUMERATION.json"),
    ("G04", "G04_INTEGRATION_WORKTREE.json"),
    ("G05", "G05_AETHER_TRUST_RECONCILIATION.json"),
    ("G06", "G06_STRICT_DIAGNOSTICS_BUILD.json"),
    ("G07", "G07_BOOTSTRAP_S234_CONVERGENCE.json"),
    ("G08", "G08_SEVEN_BACKENDS.json"),
    ("G09", "G09_HISTORICAL_REGRESSIONS.json"),
    ("G10", "G10_DIFFERENTIAL_100K.json"),
    ("G11", "G11_ABI_5000.json"),
    ("G12", "G12_METAMORPHIC_10K.json"),
    ("G13", "G13_DYNAMIS_BENCH_REPRO.json"),
    ("G14", "G14_INDEPENDENT_VERIFIER_RECONCILIATION.json"),
    ("G15", "G15_CLEANROOM_WIN_LINUX.json"),
    ("G16", "G16_AUTHENTICATED_CAPSULE.json"),
];

const EPAN_GATES: &[(&str, &str)] = &[
    ("G17", "G17_HENOSIS_AUTHENTICATION.json"),
    ("G18", "G18_REPRODUCE_9_FAILURES.json"),
    ("G19", "G19_CORPUS_24_CLASSIFICATION.json"),
    ("G20", "G20_FP_LOGICAL_CONFORMANCE.json"),
    ("G21", "G21_MATH_RUNTIME_CONFORMANCE.json"),
    ("G22", "G22_ALIGNAS_CONFORMANCE.json"),
    ("G23", "G23_THREADING_ABI_CONFORMANCE.json"),
    ("G24", "G24_FULL_HISTORICAL_REPLAY.json"),
    ("G25", "G25_DIFFERENTIAL_GENERATOR_VALIDATION.json"),
    ("G26", "G26_FRESH_BLIND_DIFFERENTIAL.json"),
    ("G27", "G27_ABI_REQUALIFICATION.json"),
    ("G28", "G28_METAMORPHIC_MUTATION.json"),
    ("G29", "G29_SEVEN_BACKENDS_REQUAL.json"),
    ("G30", "G30_BOOTSTRAP_CONVERGENCE_DDC.json"),
    ("G31", "G31_STATISTICAL_PERF_EQUIVALENCE.json"),
    ("G32", "G32_CLEANROOM_WIN_LINUX.json"),
];

fn median_sorted(vals: &mut [f64]) -> f64 {
    vals.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let n = vals.len();
    if n % 2 == 1 {
        vals[n / 2]
    } else {
        0.5 * (vals[n / 2 - 1] + vals[n / 2])
    }
}

fn check_counts_conservation(gid: &str, j: &Json) -> Result<&'static str, String> {
    let verdict = j.get("verdict")?.as_str()?;
    let v_static = if verdict == "PASS" {
        "PASS"
    } else if verdict == "FAIL" {
        "FAIL"
    } else {
        return Err(format!("{}: invalid verdict '{}'", gid, verdict));
    };

    if let (Ok(total_j), Ok(passed_j), Ok(failed_j)) = (j.get("total"), j.get("passed"), j.get("failed")) {
        let total = total_j.as_i64()?;
        let passed = passed_j.as_i64()?;
        let failed = failed_j.as_i64()?;
        let timed_out = j.get("timed_out").and_then(|v| v.as_i64()).unwrap_or(0);
        let skipped = j.get("skipped").and_then(|v| v.as_i64()).unwrap_or(0);
        if total <= 0 || passed < 0 || failed < 0 || timed_out < 0 || skipped < 0 || (passed + failed + timed_out + skipped != total) {
            return Err(format!("{}: count conservation invariant failed ({}+{}+{}+{} != {})", gid, passed, failed, timed_out, skipped, total));
        }
        if v_static == "PASS" && (failed != 0 || timed_out != 0 || skipped != 0 || passed != total) {
            return Err(format!("{}: verdict concealment (PASS with failed={} passed={}/{})", gid, failed, passed, total));
        }
    }
    Ok(v_static)
}

fn verify_bench_samples(tag: &str, sum_doc: &Json, raw_path: &Path) -> Result<(), String> {
    let exp_sha = sum_doc.get("raw_samples_sha256")?.as_str()?;
    let got_sha = sha256_file(raw_path)?;
    if exp_sha != got_sha {
        return Err(format!("{} raw_samples_sha256 mismatch: {} != {}", tag, got_sha, exp_sha));
    }
    let raw = read_json(raw_path)?;
    let raw_w = raw.get("workloads")?.as_obj()?;
    let sum_w = sum_doc.get("workloads")?.as_obj()?;
    if raw_w.len() != 16 || sum_w.len() != 16 {
        return Err(format!("{}: expected 16 workloads, got raw={} sum={}", tag, raw_w.len(), sum_w.len()));
    }
    for (wkey, rw) in raw_w {
        let sw = sum_w.get(wkey).ok_or_else(|| format!("{}: missing summary workload {}", tag, wkey))?;
        let r_cfgs = rw.get("configs")?.as_obj()?;
        let s_cfgs = sw.get("configs")?.as_obj()?;
        for (cname, rc) in r_cfgs {
            let sc = s_cfgs.get(cname).ok_or_else(|| format!("{}: missing {}/{}", tag, wkey, cname))?;
            let samp_arr = rc.get("samples_ms")?.as_arr()?;
            if samp_arr.len() < 20 {
                return Err(format!("{}/{}/{}: < 20 samples", tag, wkey, cname));
            }
            let mut vals = Vec::with_capacity(samp_arr.len());
            for sv in samp_arr {
                let x = sv.as_f64()?;
                if x <= 0.0 {
                    return Err(format!("{}/{}/{}: non-positive sample {}", tag, wkey, cname, x));
                }
                vals.push(x);
            }
            let recomp_med = median_sorted(&mut vals);
            let sum_med = sc.get("runtime")?.get("median_ms")?.as_f64()?;
            if (recomp_med - sum_med).abs() > 1e-3 {
                return Err(format!("{}/{}/{}: median mismatch {} vs {}", tag, wkey, cname, recomp_med, sum_med));
            }
        }
    }
    Ok(())
}

fn verify_henosis_history(hen_ev: &Path, g13_raw: &Path) -> Result<(usize, Vec<String>), String> {
    let mut g13_opt: Option<Json> = None;
    let mut failed_hen: Vec<String> = Vec::new();
    for (gid, fname) in HENOSIS_GATES {
        let p = hen_ev.join(fname);
        let j = read_json(&p).map_err(|e| format!("HENOSIS {}: {}", gid, e))?;
        let v = check_counts_conservation(gid, &j)?;
        if v == "FAIL" {
            failed_hen.push((*gid).to_string());
        }
        if *gid == "G13" {
            g13_opt = Some(j);
        }
    }
    if failed_hen != ["G09"] {
        return Err(format!("Expected historical HENOSIS failed gate=[G09], got {:?}", failed_hen));
    }
    let g13 = g13_opt.ok_or("missing HENOSIS G13")?;
    verify_bench_samples("G13", &g13, g13_raw)?;
    Ok((HENOSIS_GATES.len(), failed_hen))
}

fn verify_epanorthosis(
    epan_ev: &Path,
    g31_raw: &Path,
    include_g34: bool,
) -> Result<(usize, String, Vec<String>), String> {
    let mut zcc_sha_ref: Option<String> = None;
    let mut g31_opt: Option<Json> = None;
    let mut failed_gates: Vec<String> = Vec::new();

    for &(gid, fname) in EPAN_GATES {
        let p = epan_ev.join(fname);
        let j = read_json(&p).map_err(|e| format!("{}: {}", gid, e))?;
        let v = check_counts_conservation(gid, &j)?;
        if v == "FAIL" {
            failed_gates.push(gid.to_string());
        }
        if matches!(gid, "G20" | "G21" | "G22" | "G23" | "G24" | "G25" | "G26" | "G27" | "G28" | "G29" | "G30" | "G31" | "G32") {
            let zsha = j.get("zcc_sha256")?.as_str()?.to_string();
            if zsha.len() != 64 {
                return Err(format!("{}: invalid zcc_sha256", gid));
            }
            if let Some(ref exp) = zcc_sha_ref {
                if &zsha != exp {
                    return Err(format!("{}: zcc_sha256 drift {} != {}", gid, zsha, exp));
                }
            } else {
                zcc_sha_ref = Some(zsha);
            }
        }
        if gid == "G24" {
            let rem = j.get("corpus_compiler_defects_remaining")?.as_i64()?;
            if v == "PASS" && rem != 0 {
                return Err(format!("G24 PASS claimed with corpus_compiler_defects_remaining={}", rem));
            }
        }
        if gid == "G25" {
            let ubs = j.get("safe_signed_differential_suite")?.get("ubsan_clean_batches")?.as_i64()?;
            if v == "PASS" && ubs < 50 {
                return Err(format!("G25 expected 50 UBSan signed batches, got {}", ubs));
            }
        }
        if gid == "G30" {
            let ddc_ok = j.get("wheeler_ddc_gcc15_vs_clang21")?.get("pass")?.as_bool()?;
            if v == "PASS" && !ddc_ok {
                return Err("G30 wheeler_ddc pass=false".to_string());
            }
        }
        if gid == "G31" {
            let tost_m11 = j.get("geomean_tost")?.get("main11_vs_henosis_O2")?.get("tost_equivalent")?.as_bool()?;
            let tost_a16 = j.get("geomean_tost")?.get("all16_vs_henosis_O2")?.get("tost_equivalent")?.as_bool()?;
            if v == "PASS" && (!tost_m11 || !tost_a16) {
                return Err("G31 PASS claimed with tost_equivalent=false".to_string());
            }
            g31_opt = Some(j);
        }
    }

    let mut total_checked = EPAN_GATES.len();
    if include_g34 {
        let g34 = read_json(&epan_ev.join("G34_AUTHENTICATED_CAPSULE.json")).map_err(|e| format!("G34: {}", e))?;
        let v34 = check_counts_conservation("G34", &g34)?;
        if v34 == "FAIL" {
            failed_gates.push("G34".to_string());
        }
        total_checked += 1;
    }

    let g31 = g31_opt.ok_or("missing G31")?;
    verify_bench_samples("G31", &g31, g31_raw)?;
    let zsha = zcc_sha_ref.ok_or("missing EPANORTHOSIS zcc_sha256")?;
    Ok((total_checked, zsha, failed_gates))
}

fn collect_files(root: &Path, cur: &Path, out: &mut Vec<String>) -> Result<(), String> {
    for ent in fs::read_dir(cur).map_err(|e| format!("readdir {:?}: {}", cur, e))? {
        let ent = ent.map_err(|e| e.to_string())?;
        let p = ent.path();
        if p.is_dir() {
            collect_files(root, &p, out)?;
        } else if p.is_file() {
            let rel = p.strip_prefix(root).map_err(|e| e.to_string())?;
            out.push(rel.to_string_lossy().replace('\\', "/"));
        }
    }
    Ok(())
}

fn merkle_root_hex(leaves: &[(String, String)]) -> String {
    if leaves.is_empty() {
        return sha256_bytes(b"EMPTY");
    }
    let mut layer: Vec<String> = leaves.iter().map(|(p, h)| sha256_bytes(format!("LEAF:{}:{}", p, h).as_bytes())).collect();
    while layer.len() > 1 {
        let mut next = Vec::with_capacity((layer.len() + 1) / 2);
        let mut i = 0;
        while i < layer.len() {
            let l = &layer[i];
            let r = if i + 1 < layer.len() { &layer[i + 1] } else { &layer[i] };
            next.push(sha256_bytes(format!("NODE:{}:{}", l, r).as_bytes()));
            i += 2;
        }
        layer = next;
    }
    layer[0].clone()
}

fn decode_b64(s: &str) -> Result<Vec<u8>, String> {
    let mut out = Vec::new();
    let mut val: u32 = 0;
    let mut valb: i32 = -8;
    for &b in s.as_bytes() {
        if matches!(b, b' ' | b'\n' | b'\r' | b'\t') {
            continue;
        }
        if b == b'=' {
            break;
        }
        let d: u32 = match b {
            b'A'..=b'Z' => (b - b'A') as u32,
            b'a'..=b'z' => (b - b'a' + 26) as u32,
            b'0'..=b'9' => (b - b'0' + 52) as u32,
            b'+' => 62,
            b'/' => 63,
            _ => return Err("invalid base64 char".to_string()),
        };
        val = (val << 6) + d;
        valb += 6;
        if valb >= 0 {
            out.push(((val >> valb) & 0xFF) as u8);
            valb -= 8;
        }
    }
    Ok(out)
}

fn verify_capsule(cap_dir: &Path) -> Result<(usize, String, String), String> {
    let excludes: BTreeSet<&str> = [
        "manifest/SHA256SUMS",
        "manifest/CAPSULE_MANIFEST.json",
        "manifest/CAPSULE_SIGNATURE.json",
        "zkaedi_epanorthosis_omega_capsule.tar.gz",
    ]
    .iter()
    .copied()
    .collect();

    let sums_path = cap_dir.join("manifest").join("SHA256SUMS");
    let manifest_path = cap_dir.join("manifest").join("CAPSULE_MANIFEST.json");
    let sig_json_path = cap_dir.join("manifest").join("CAPSULE_SIGNATURE.json");
    let pubkey_path = cap_dir.join("manifest").join("EPANORTHOSIS_PUBLIC_KEY.pem");

    let sums_bytes = fs::read(&sums_path).map_err(|e| format!("read SHA256SUMS: {}", e))?;
    let sums_sha = sha256_bytes(&sums_bytes);
    let sums_txt = std::str::from_utf8(&sums_bytes).map_err(|_| "SHA256SUMS utf8")?;

    let mut listed: BTreeMap<String, String> = BTreeMap::new();
    for line in sums_txt.lines() {
        if line.trim().is_empty() {
            continue;
        }
        let mut parts = line.splitn(2, "  ");
        let digest = parts.next().ok_or("bad SHA256SUMS line")?;
        let rel = parts.next().ok_or("bad SHA256SUMS path")?;
        if digest.len() != 64 || excludes.contains(rel) {
            return Err(format!("invalid SHA256SUMS entry {}", rel));
        }
        if listed.insert(rel.to_string(), digest.to_string()).is_some() {
            return Err(format!("duplicate entry in SHA256SUMS: {}", rel));
        }
    }

    let mut all_disk = Vec::new();
    collect_files(cap_dir, cap_dir, &mut all_disk)?;
    let disk_payload: BTreeSet<String> = all_disk.into_iter().filter(|p| !excludes.contains(p.as_str())).collect();
    let listed_keys: BTreeSet<String> = listed.keys().cloned().collect();
    if disk_payload != listed_keys {
        return Err(format!("SHA256SUMS coverage mismatch: disk={} vs listed={}", disk_payload.len(), listed_keys.len()));
    }

    let mut leaves: Vec<(String, String)> = Vec::with_capacity(listed.len());
    for (rel, exp_sha) in &listed {
        let fp = cap_dir.join(rel);
        let got_sha = sha256_file(&fp)?;
        if &got_sha != exp_sha {
            return Err(format!("SHA256 mismatch on {}: {} != {}", rel, got_sha, exp_sha));
        }
        leaves.push((rel.clone(), exp_sha.clone()));
    }

    let manifest_bytes = fs::read(&manifest_path).map_err(|e| format!("read CAPSULE_MANIFEST: {}", e))?;
    let manifest = parse_json_bytes(&manifest_bytes)?;
    if manifest.get("sha256sums_sha256")?.as_str()? != sums_sha {
        return Err("CAPSULE_MANIFEST sha256sums_sha256 mismatch".to_string());
    }
    let calc_merkle = merkle_root_hex(&leaves);
    if manifest.get("payload_merkle_root")?.as_str()? != calc_merkle {
        return Err("CAPSULE_MANIFEST payload_merkle_root mismatch".to_string());
    }
    let trust = manifest.get("signer_trust_status")?.as_str()?.to_string();
    let pub_sha = sha256_file(&pubkey_path)?;
    if manifest.get("public_key_sha256")?.as_str()? != pub_sha {
        return Err("CAPSULE_MANIFEST public_key_sha256 mismatch".to_string());
    }

    let sig_doc = read_json(&sig_json_path)?;
    let sig_raw = decode_b64(sig_doc.get("signature_b64")?.as_str()?)?;
    let mut tmp_msg = env::temp_dir();
    tmp_msg.push(format!("epan_rust_v_msg_{}.bin", std::process::id()));
    let mut tmp_sig = env::temp_dir();
    tmp_sig.push(format!("epan_rust_v_sig_{}.bin", std::process::id()));

    let mut msg_bytes = Vec::with_capacity(DOMAIN_SEP.len() + manifest_bytes.len());
    msg_bytes.extend_from_slice(DOMAIN_SEP);
    msg_bytes.extend_from_slice(&manifest_bytes);
    fs::write(&tmp_msg, &msg_bytes).map_err(|e| e.to_string())?;
    fs::write(&tmp_sig, &sig_raw).map_err(|e| e.to_string())?;

    let out = Command::new("openssl")
        .args(["pkeyutl", "-verify", "-rawin", "-pubin", "-inkey"])
        .arg(&pubkey_path)
        .arg("-in")
        .arg(&tmp_msg)
        .arg("-sigfile")
        .arg(&tmp_sig)
        .output();
    let _ = fs::remove_file(&tmp_msg);
    let _ = fs::remove_file(&tmp_sig);

    let out = out.map_err(|e| format!("openssl exec: {}", e))?;
    if !out.status.success() {
        return Err(format!("Ed25519 verify failed: {}", String::from_utf8_lossy(&out.stderr)));
    }
    Ok((listed.len(), calc_merkle, trust))
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let mut hen_ev: Option<PathBuf> = None;
    let mut g13_raw: Option<PathBuf> = None;
    let mut epan_ev: Option<PathBuf> = None;
    let mut g31_raw: Option<PathBuf> = None;
    let mut cap_dir: Option<PathBuf> = None;
    let mut require_all_pass = false;
    let mut include_g34 = false;

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--henosis-evidence" if i + 1 < args.len() => { hen_ev = Some(PathBuf::from(&args[i + 1])); i += 2; }
            "--g13-raw" if i + 1 < args.len() => { g13_raw = Some(PathBuf::from(&args[i + 1])); i += 2; }
            "--epan-evidence" if i + 1 < args.len() => { epan_ev = Some(PathBuf::from(&args[i + 1])); i += 2; }
            "--g31-raw" if i + 1 < args.len() => { g31_raw = Some(PathBuf::from(&args[i + 1])); i += 2; }
            "--capsule-dir" if i + 1 < args.len() => { cap_dir = Some(PathBuf::from(&args[i + 1])); i += 2; }
            "--require-all-pass" => { require_all_pass = true; i += 1; }
            "--include-g34" => { include_g34 = true; i += 1; }
            other => { eprintln!("Unknown arg: {}", other); std::process::exit(2); }
        }
    }

    if let Some(ref cdir) = cap_dir {
        let h_ev = hen_ev.unwrap_or_else(|| cdir.join("evidence").join("henosis_omega"));
        let r13 = g13_raw.unwrap_or_else(|| cdir.join("evidence").join("G13_RAW_SAMPLES.json"));
        let e_ev = epan_ev.unwrap_or_else(|| cdir.join("evidence").join("epanorthosis_omega"));
        let r31 = g31_raw.unwrap_or_else(|| cdir.join("evidence").join("G31_RAW_SAMPLES.json"));

        let (nh, h_fails) = match verify_henosis_history(&h_ev, &r13) {
            Ok(v) => v,
            Err(e) => { eprintln!("VERIFY_FAIL(henosis): {}", e); std::process::exit(1); }
        };
        let (ne, zsha, e_fails) = match verify_epanorthosis(&e_ev, &r31, include_g34) {
            Ok(v) => v,
            Err(e) => { eprintln!("VERIFY_FAIL(epanorthosis): {}", e); std::process::exit(1); }
        };
        let (nf, merkle, trust) = match verify_capsule(cdir) {
            Ok(v) => v,
            Err(e) => { eprintln!("VERIFY_FAIL(capsule): {}", e); std::process::exit(1); }
        };
        if require_all_pass && !e_fails.is_empty() {
            eprintln!("HOLD_MAIN_MERGE failed_gates=[{}]", e_fails.join(","));
            std::process::exit(3);
        }
        let disp = if e_fails.is_empty() { "READY_FOR_MAIN_MERGE_REVIEW" } else { "HOLD_MAIN_MERGE" };
        println!(
            "EPANORTHOSIS_RUST_VERIFY PASS henosis_gates={} henosis_fails=[{}] epan_gates={} files={} zcc_sha256={} merkle={} trust={} disposition=[{}] failed=[{}]",
            nh, h_fails.join(","), ne, nf, zsha, merkle, trust, disp, e_fails.join(",")
        );
    } else if let (Some(h_ev), Some(r13), Some(e_ev), Some(r31)) = (hen_ev, g13_raw, epan_ev, g31_raw) {
        let (nh, h_fails) = match verify_henosis_history(&h_ev, &r13) {
            Ok(v) => v,
            Err(e) => { eprintln!("VERIFY_FAIL(henosis): {}", e); std::process::exit(1); }
        };
        let (ne, zsha, e_fails) = match verify_epanorthosis(&e_ev, &r31, include_g34) {
            Ok(v) => v,
            Err(e) => { eprintln!("VERIFY_FAIL(epanorthosis): {}", e); std::process::exit(1); }
        };
        if require_all_pass && !e_fails.is_empty() {
            eprintln!("HOLD_MAIN_MERGE failed_gates=[{}]", e_fails.join(","));
            std::process::exit(3);
        }
        let disp = if e_fails.is_empty() { "READY_FOR_MAIN_MERGE_REVIEW" } else { "HOLD_MAIN_MERGE" };
        println!(
            "EPANORTHOSIS_RUST_VERIFY PASS henosis_gates={} henosis_fails=[{}] epan_gates={} zcc_sha256={} disposition=[{}] failed=[{}]",
            nh, h_fails.join(","), ne, zsha, disp, e_fails.join(",")
        );
    } else {
        eprintln!("Usage: epanorthosis_rust_verifier (--henosis-evidence DIR --g13-raw FILE --epan-evidence DIR --g31-raw FILE | --capsule-dir DIR) [--require-all-pass] [--include-g34]");
        std::process::exit(2);
    }
}
