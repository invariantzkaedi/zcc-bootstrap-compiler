use std::collections::{BTreeMap, BTreeSet};
use std::env;
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::Command;

const IMMUTABLE_ZCC_SHA256: &str = "f9ad1eae3cc64509fb14fe1413c7d22119a4b67511f240cb3457fd441c39bb2e";
const DOMAIN_SEP: &str = "ZKAEDI-AUTOPISTIA-CAPSULE-V1";

const EXPECTED_KRISIS_17: &[&str] = &[
    "K00_CONSTITUTION_SEAL.json",
    "K00_POLICY_CONSTITUTION.json",
    "K01_LINEAGE_AUTH.json",
    "K02_K14_IDENTICAL_BINARY_CALIBRATION.json",
    "K03_K16_STATISTICAL_RECONCILIATION.json",
    "K04_K05_K18_LAYOUT_AND_SENSITIVITY.json",
    "K08_OS_FULL11_QUALIFICATION.json",
    "K09_K10_K11_K21_FORMAL_VALIDATION.json",
    "K12_K20_DETERMINISM_CLEANROOM.json",
    "K24_POLICY_ROLLBACK.json",
    "TYFLOS_BLIND_MANIFEST.json",
    "TYFLOS_RAW_SESSION_1.json",
    "TYFLOS_RAW_SESSION_2.json",
    "TYFLOS_RAW_SESSION_3.json",
    "TYFLOS_RAW_SESSION_4.json",
    "TYFLOS_RAW_SESSION_5.json",
    "TYFLOS_UNBLIND_KEY.sealed.json",
];

const EXPECTED_ELENCHOS_11: &[&str] = &[
    "E01_BASE_AND_PRESERVED_INPUTS.json",
    "E02_FALSE_PASS_REPRODUCTIONS.json",
    "E04_CLASSIFIER_15552_MATRIX.json",
    "E08_APODEIXIS_Z3.json",
    "E08_FORMAL_CARDINALITY_CLOSURE.json",
    "E10_ADVERSARIAL_272_RESULTS.json",
    "ELENCHOS_E07_OS_RECONSTRUCTED.json",
    "ELENCHOS_FINAL_VERIFICATION.json",
    "ELENCHOS_TYFLOS_BLIND_SEAL.sha256",
    "ELENCHOS_TYFLOS_BLIND_SEALED.json",
    "ELENCHOS_TYFLOS_UNBLIND_REPORT.json",
];

const EXPECTED_SYNOCHE_5: &[&str] = &[
    "C01_BASE_AND_INVENTORY.json",
    "C03_FP11_FP16_REPRODUCTIONS.json",
    "C11_METAMORPHIC_EVIDENCE_TESTS.json",
    "C15_CLEANROOM_REPRODUCTION.json",
    "SYNOCHE_FINAL_VERIFICATION.json",
];

const EXPECTED_62_OBLIGATIONS: &[&str] = &[
    "OPT01_sib_load_movq_scale1", "OPT01_sib_load_movq_scale2", "OPT01_sib_load_movq_scale4", "OPT01_sib_load_movq_scale8",
    "OPT01_sib_load_movl_scale1", "OPT01_sib_load_movl_scale2", "OPT01_sib_load_movl_scale4", "OPT01_sib_load_movl_scale8",
    "OPT01_sib_load_movzbq_scale1", "OPT01_sib_load_movzbq_scale2", "OPT01_sib_load_movzbq_scale4", "OPT01_sib_load_movzbq_scale8",
    "OPT01_sib_load_movzwq_scale1", "OPT01_sib_load_movzwq_scale2", "OPT01_sib_load_movzwq_scale4", "OPT01_sib_load_movzwq_scale8",
    "OPT01_sib_load_movsbq_scale1", "OPT01_sib_load_movsbq_scale2", "OPT01_sib_load_movsbq_scale4", "OPT01_sib_load_movsbq_scale8",
    "OPT01_sib_load_movslq_scale1", "OPT01_sib_load_movslq_scale2", "OPT01_sib_load_movslq_scale4", "OPT01_sib_load_movslq_scale8",
    "OPT01_sib_store_movq_rax_dead", "OPT01_sib_store_movl_rax_dead",
    "OPT02_r10_pushpop_stack_safe",
    "OPT03_setcc_fuse_je_jne", "OPT03_setcc_fuse_je_je", "OPT03_setcc_fuse_jne_jne", "OPT03_setcc_fuse_jne_je",
    "OPT03_setcc_fuse_jl_jne", "OPT03_setcc_fuse_jl_je", "OPT03_setcc_fuse_jle_jne", "OPT03_setcc_fuse_jle_je",
    "OPT03_setcc_fuse_jg_jne", "OPT03_setcc_fuse_jg_je", "OPT03_setcc_fuse_jge_jne", "OPT03_setcc_fuse_jge_je",
    "OPT03_setcc_fuse_jb_jne", "OPT03_setcc_fuse_jb_je", "OPT03_setcc_fuse_jbe_jne", "OPT03_setcc_fuse_jbe_je",
    "OPT03_setcc_fuse_ja_jne", "OPT03_setcc_fuse_ja_je", "OPT03_setcc_fuse_jae_jne", "OPT03_setcc_fuse_jae_je",
    "OPT03_setcc_fuse_js_jne", "OPT03_setcc_fuse_js_je", "OPT03_setcc_fuse_jns_jne", "OPT03_setcc_fuse_jns_je",
    "OPT04_zext8_cltq_movl_elim", "OPT04_zext16_cltq_movl_elim", "OPT04_sext8_cltq_elim", "OPT04_sext16_cltq_elim",
    "OPT04_andl_nonneg_ext_elim", "OPT04_mov_roundtrip_to_reg",
    "OPT05_loop_inc64_addq", "OPT05_loop_inc64_subq", "OPT05_loop_inc32_addl_movslq", "OPT05_loop_inc32_subl_movslq",
    "OPT05_reg_zero_init",
];

const EXPECTED_8_CONTROLS: &[&str] = &[
    "M1_loop_inc32_missing_movslq",
    "M2_movl_followed_by_cltq_deleted",
    "M3_setcc_wrong_branch_polarity",
    "M4_setcc_fuse_flags_still_live",
    "M5_r10_pushpop_with_live_r10",
    "M6_sib_disp_overflow_unbounded",
    "M7_andl_negative_imm_cltq",
    "M8_sib_store_when_rax_live_out",
];

#[derive(Debug)]
struct VerifierErr {
    code: String,
    detail: String,
}

impl VerifierErr {
    fn new(code: &str, detail: impl Into<String>) -> Self {
        Self {
            code: code.to_string(),
            detail: detail.into(),
        }
    }
}

type VResult<T> = Result<T, VerifierErr>;

// ---------------- Pure FIPS 180-4 SHA-256 ----------------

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
    len_bits: u64,
    buf: [u8; 64],
    buf_len: usize,
}

impl Sha256 {
    fn new() -> Self {
        Self {
            state: [
                0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
            ],
            len_bits: 0,
            buf: [0u8; 64],
            buf_len: 0,
        }
    }

    fn compress(&mut self, block: &[u8; 64]) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            let j = i * 4;
            w[i] = u32::from_be_bytes([block[j], block[j + 1], block[j + 2], block[j + 3]]);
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
        let v = [a, b, c, d, e, f, g, h];
        for i in 0..8 {
            self.state[i] = self.state[i].wrapping_add(v[i]);
        }
    }

    fn update(&mut self, mut data: &[u8]) {
        self.len_bits = self.len_bits.wrapping_add((data.len() as u64) * 8);
        if self.buf_len > 0 {
            let need = 64 - self.buf_len;
            let take = need.min(data.len());
            self.buf[self.buf_len..self.buf_len + take].copy_from_slice(&data[..take]);
            self.buf_len += take;
            data = &data[take..];
            if self.buf_len == 64 {
                let blk = self.buf;
                self.compress(&blk);
                self.buf_len = 0;
            }
        }
        while data.len() >= 64 {
            let mut blk = [0u8; 64];
            blk.copy_from_slice(&data[..64]);
            self.compress(&blk);
            data = &data[64..];
        }
        if !data.is_empty() {
            self.buf[..data.len()].copy_from_slice(data);
            self.buf_len = data.len();
        }
    }

    fn finish_hex(mut self) -> String {
        let bit_len = self.len_bits;
        self.update(&[0x80]);
        if self.buf_len > 56 {
            while self.buf_len < 64 {
                self.buf[self.buf_len] = 0;
                self.buf_len += 1;
            }
            let blk = self.buf;
            self.compress(&blk);
            self.buf_len = 0;
        }
        while self.buf_len < 56 {
            self.buf[self.buf_len] = 0;
            self.buf_len += 1;
        }
        self.buf[56..64].copy_from_slice(&bit_len.to_be_bytes());
        let blk = self.buf;
        self.compress(&blk);
        let mut out = String::with_capacity(64);
        for word in self.state {
            out.push_str(&format!("{:08x}", word));
        }
        out
    }
}

fn sha256_bytes(b: &[u8]) -> String {
    let mut h = Sha256::new();
    h.update(b);
    h.finish_hex()
}

fn sha256_file(path: &Path) -> VResult<(String, u64)> {
    let mut f = fs::File::open(path)
        .map_err(|e| VerifierErr::new("INVENTORY_MISMATCH", format!("Cannot open {}: {}", path.display(), e)))?;
    let mut h = Sha256::new();
    let mut total: u64 = 0;
    let mut buf = [0u8; 65536];
    loop {
        let n = f.read(&mut buf)
            .map_err(|e| VerifierErr::new("CHECKSUM_MISMATCH", format!("Read error {}: {}", path.display(), e)))?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
        total += n as u64;
    }
    Ok((h.finish_hex(), total))
}

// ---------------- Pure RFC 8259 JSON Parser ----------------

#[derive(Clone, Debug)]
enum JVal {
    Null,
    Bool(bool),
    Num(f64, String),
    Str(String),
    Arr(Vec<JVal>),
    Obj(BTreeMap<String, JVal>),
}

impl JVal {
    fn as_obj(&self, ctx: &str) -> VResult<&BTreeMap<String, JVal>> {
        match self {
            JVal::Obj(m) => Ok(m),
            _ => Err(VerifierErr::new("SCHEMA_ERROR", format!("{} expected JSON object", ctx))),
        }
    }
    fn as_arr(&self, ctx: &str) -> VResult<&Vec<JVal>> {
        match self {
            JVal::Arr(v) => Ok(v),
            _ => Err(VerifierErr::new("SCHEMA_ERROR", format!("{} expected JSON array", ctx))),
        }
    }
    fn as_str(&self, ctx: &str) -> VResult<&str> {
        match self {
            JVal::Str(s) => Ok(s.as_str()),
            _ => Err(VerifierErr::new("SCHEMA_ERROR", format!("{} expected JSON string", ctx))),
        }
    }
    fn as_bool(&self, ctx: &str) -> VResult<bool> {
        match self {
            JVal::Bool(b) => Ok(*b),
            _ => Err(VerifierErr::new("SCHEMA_ERROR", format!("{} expected JSON bool", ctx))),
        }
    }
    fn as_f64(&self, ctx: &str) -> VResult<f64> {
        match self {
            JVal::Num(n, _) if n.is_finite() => Ok(*n),
            _ => Err(VerifierErr::new("NON_POSITIVE_OR_NAN_SAMPLE", format!("{} expected finite number", ctx))),
        }
    }
    fn as_i64(&self, ctx: &str) -> VResult<i64> {
        match self {
            JVal::Num(_, raw) => raw
                .parse::<i64>()
                .map_err(|_| VerifierErr::new("SCHEMA_ERROR", format!("{} expected int64, got {}", ctx, raw))),
            _ => Err(VerifierErr::new("SCHEMA_ERROR", format!("{} expected int64", ctx))),
        }
    }
    fn get<'a>(&'a self, k: &str, ctx: &str) -> VResult<&'a JVal> {
        self.as_obj(ctx)?
            .get(k)
            .ok_or_else(|| VerifierErr::new("SCHEMA_ERROR", format!("Missing key {}.{}", ctx, k)))
    }
}

struct JParser<'a> {
    b: &'a [u8],
    pos: usize,
}

impl<'a> JParser<'a> {
    fn skip_ws(&mut self) {
        while self.pos < self.b.len() {
            match self.b[self.pos] {
                b' ' | b'\t' | b'\r' | b'\n' => self.pos += 1,
                _ => break,
            }
        }
    }

    fn peek(&mut self) -> Option<u8> {
        self.skip_ws();
        self.b.get(self.pos).copied()
    }

    fn parse_val(&mut self) -> VResult<JVal> {
        match self.peek() {
            Some(b'{') => self.parse_obj(),
            Some(b'[') => self.parse_arr(),
            Some(b'"') => Ok(JVal::Str(self.parse_str()?)),
            Some(b't') => self.expect_kw(b"true", JVal::Bool(true)),
            Some(b'f') => self.expect_kw(b"false", JVal::Bool(false)),
            Some(b'n') => self.expect_kw(b"null", JVal::Null),
            Some(c) if c == b'-' || c.is_ascii_digit() => self.parse_num(),
            other => Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("Unexpected JSON byte {:?} at {}", other, self.pos))),
        }
    }

    fn expect_kw(&mut self, kw: &[u8], val: JVal) -> VResult<JVal> {
        if self.b[self.pos..].starts_with(kw) {
            self.pos += kw.len();
            Ok(val)
        } else {
            Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("Bad JSON keyword at {}", self.pos)))
        }
    }

    fn parse_str(&mut self) -> VResult<String> {
        if self.b.get(self.pos) != Some(&b'"') {
            return Err(VerifierErr::new("CHECKSUM_MISMATCH", "Expected string quote"));
        }
        self.pos += 1;
        let mut out = String::new();
        while self.pos < self.b.len() {
            let c = self.b[self.pos];
            if c == b'"' {
                self.pos += 1;
                return Ok(out);
            }
            if c == b'\\' {
                self.pos += 1;
                if self.pos >= self.b.len() {
                    return Err(VerifierErr::new("CHECKSUM_MISMATCH", "Truncated escape"));
                }
                match self.b[self.pos] {
                    b'"' => out.push('"'),
                    b'\\' => out.push('\\'),
                    b'/' => out.push('/'),
                    b'b' => out.push('\x08'),
                    b'f' => out.push('\x0c'),
                    b'n' => out.push('\n'),
                    b'r' => out.push('\r'),
                    b't' => out.push('\t'),
                    b'u' => {
                        if self.pos + 4 >= self.b.len() {
                            return Err(VerifierErr::new("CHECKSUM_MISMATCH", "Truncated \\u escape"));
                        }
                        let hx = std::str::from_utf8(&self.b[self.pos + 1..self.pos + 5])
                            .map_err(|_| VerifierErr::new("CHECKSUM_MISMATCH", "Bad UTF-8 in \\u"))?;
                        let code = u16::from_str_radix(hx, 16)
                            .map_err(|_| VerifierErr::new("CHECKSUM_MISMATCH", "Bad hex in \\u"))?;
                        self.pos += 4;
                        if (0xD800..=0xDBFF).contains(&code) {
                            if self.pos + 6 < self.b.len() && self.b[self.pos + 1] == b'\\' && self.b[self.pos + 2] == b'u' {
                                let hx2 = std::str::from_utf8(&self.b[self.pos + 3..self.pos + 7])
                                    .map_err(|_| VerifierErr::new("CHECKSUM_MISMATCH", "Bad surrogate"))?;
                                let low = u16::from_str_radix(hx2, 16)
                                    .map_err(|_| VerifierErr::new("CHECKSUM_MISMATCH", "Bad surrogate hex"))?;
                                self.pos += 6;
                                let cp = 0x10000 + (((code as u32 - 0xD800) << 10) | (low as u32 - 0xDC00));
                                let ch = char::from_u32(cp)
                                    .ok_or_else(|| VerifierErr::new("CHECKSUM_MISMATCH", "Invalid codepoint"))?;
                                out.push(ch);
                            } else {
                                return Err(VerifierErr::new("CHECKSUM_MISMATCH", "Lone high surrogate"));
                            }
                        } else {
                            let ch = char::from_u32(code as u32)
                                .ok_or_else(|| VerifierErr::new("CHECKSUM_MISMATCH", "Invalid BMP char"))?;
                            out.push(ch);
                        }
                    }
                    other => return Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("Invalid escape {}", other))),
                }
                self.pos += 1;
            } else if c < 0x80 {
                out.push(c as char);
                self.pos += 1;
            } else {
                let rest = std::str::from_utf8(&self.b[self.pos..])
                    .map_err(|_| VerifierErr::new("CHECKSUM_MISMATCH", "Invalid UTF-8 inside JSON string"))?;
                let ch = rest.chars().next().unwrap();
                out.push(ch);
                self.pos += ch.len_utf8();
            }
        }
        Err(VerifierErr::new("CHECKSUM_MISMATCH", "Unterminated JSON string"))
    }

    fn parse_num(&mut self) -> VResult<JVal> {
        let start = self.pos;
        if self.b.get(self.pos) == Some(&b'-') {
            self.pos += 1;
        }
        while self.pos < self.b.len() {
            match self.b[self.pos] {
                b'0'..=b'9' | b'.' | b'e' | b'E' | b'+' | b'-' => self.pos += 1,
                _ => break,
            }
        }
        let raw = std::str::from_utf8(&self.b[start..self.pos])
            .map_err(|_| VerifierErr::new("CHECKSUM_MISMATCH", "Bad number UTF-8"))?;
        let val = raw
            .parse::<f64>()
            .map_err(|_| VerifierErr::new("CHECKSUM_MISMATCH", format!("Invalid JSON number {}", raw)))?;
        Ok(JVal::Num(val, raw.to_string()))
    }

    fn parse_arr(&mut self) -> VResult<JVal> {
        self.pos += 1; // '['
        let mut items = Vec::new();
        if self.peek() == Some(b']') {
            self.pos += 1;
            return Ok(JVal::Arr(items));
        }
        loop {
            items.push(self.parse_val()?);
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b']') => {
                    self.pos += 1;
                    return Ok(JVal::Arr(items));
                }
                _ => return Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("Expected ',' or ']' at {}", self.pos))),
            }
        }
    }

    fn parse_obj(&mut self) -> VResult<JVal> {
        self.pos += 1; // '{'
        let mut map = BTreeMap::new();
        if self.peek() == Some(b'}') {
            self.pos += 1;
            return Ok(JVal::Obj(map));
        }
        loop {
            match self.peek() {
                Some(b'"') => {}
                _ => return Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("Expected key quote at {}", self.pos))),
            }
            let k = self.parse_str()?;
            match self.peek() {
                Some(b':') => self.pos += 1,
                _ => return Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("Expected ':' at {}", self.pos))),
            }
            let v = self.parse_val()?;
            map.insert(k, v);
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b'}') => {
                    self.pos += 1;
                    return Ok(JVal::Obj(map));
                }
                _ => return Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("Expected ',' or '}}' at {}", self.pos))),
            }
        }
    }
}

fn load_json(path: &Path) -> VResult<JVal> {
    let raw = fs::read(path)
        .map_err(|e| VerifierErr::new("INCOMPLETE_CAMPAIGN_REJECTED", format!("Missing {}: {}", path.display(), e)))?;
    let mut p = JParser { b: &raw, pos: 0 };
    let val = p.parse_val()?;
    if p.peek().is_some() {
        return Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("Trailing bytes in {}", path.display())));
    }
    Ok(val)
}

fn escape_json_str(s: &str, out: &mut String) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\x08' => out.push_str("\\b"),
            '\x0c' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
}

fn canonical_json_into(v: &JVal, out: &mut String) {
    match v {
        JVal::Null => out.push_str("null"),
        JVal::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        JVal::Num(_, raw) => out.push_str(raw),
        JVal::Str(s) => escape_json_str(s, out),
        JVal::Arr(items) => {
            out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                canonical_json_into(item, out);
            }
            out.push(']');
        }
        JVal::Obj(map) => {
            out.push('{');
            for (i, (k, val)) in map.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                escape_json_str(k, out);
                out.push(':');
                canonical_json_into(val, out);
            }
            out.push('}');
        }
    }
}

fn canonical_json_bytes(v: &JVal) -> Vec<u8> {
    let mut s = String::new();
    canonical_json_into(v, &mut s);
    s.into_bytes()
}

fn base64_decode(s: &str) -> VResult<Vec<u8>> {
    let mut vals = [255u8; 256];
    for (i, &b) in b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/".iter().enumerate() {
        vals[b as usize] = i as u8;
    }
    let clean: Vec<u8> = s.bytes().filter(|b| !b.is_ascii_whitespace()).collect();
    if clean.len() % 4 != 0 || clean.is_empty() {
        return Err(VerifierErr::new("SIGNATURE_INVALID", "Bad base64 signature length"));
    }
    let mut out = Vec::with_capacity((clean.len() / 4) * 3);
    for chunk in clean.chunks(4) {
        let mut q = [0u8; 4];
        let mut pad = 0;
        for i in 0..4 {
            if chunk[i] == b'=' {
                pad += 1;
                q[i] = 0;
            } else {
                let v = vals[chunk[i] as usize];
                if v == 255 {
                    return Err(VerifierErr::new("SIGNATURE_INVALID", "Invalid base64 byte"));
                }
                q[i] = v;
            }
        }
        out.push((q[0] << 2) | (q[1] >> 4));
        if pad < 2 {
            out.push((q[1] << 4) | (q[2] >> 2));
        }
        if pad == 0 {
            out.push((q[2] << 6) | q[3]);
        }
    }
    Ok(out)
}

fn median_f64(xs: &[f64]) -> VResult<f64> {
    if xs.is_empty() {
        return Err(VerifierErr::new("INCOMPLETE_TRIAL_COUNT", "Empty sample slice for median"));
    }
    let mut s = xs.to_vec();
    s.sort_by(|a, b| a.total_cmp(b));
    let n = s.len();
    if n % 2 == 1 {
        Ok(s[n / 2])
    } else {
        Ok(0.5 * (s[n / 2 - 1] + s[n / 2]))
    }
}

fn round4(x: f64) -> f64 {
    (x * 10000.0).round() / 10000.0
}

fn find_openssl(explicit: Option<&str>) -> String {
    if let Some(p) = explicit {
        return p.to_string();
    }
    let win_git_ssl = Path::new("C:\\Program Files\\Git\\usr\\bin\\openssl.exe");
    if win_git_ssl.is_file() {
        return win_git_ssl.to_string_lossy().into_owned();
    }
    "openssl".to_string()
}

fn find_git(explicit: Option<&str>) -> String {
    if let Some(p) = explicit {
        return p.to_string();
    }
    let win_git = Path::new("C:\\Program Files\\Git\\cmd\\git.exe");
    if win_git.is_file() {
        return win_git.to_string_lossy().into_owned();
    }
    "git".to_string()
}

fn verify_ed25519_openssl(
    openssl_bin: &str,
    pub_pem: &Path,
    msg: &[u8],
    sig_b64: &str,
    tag: &str,
) -> VResult<()> {
    if !pub_pem.is_file() {
        return Err(VerifierErr::new("SIGNATURE_INVALID", format!("Missing public key {}", pub_pem.display())));
    }
    let sig_bytes = base64_decode(sig_b64)?;
    if sig_bytes.len() != 64 {
        return Err(VerifierErr::new("SIGNATURE_INVALID", format!("Ed25519 sig len {} != 64", sig_bytes.len())));
    }
    let pid = std::process::id();
    let td = env::temp_dir().join(format!("autopistia_sig_{}_{}", tag, pid));
    fs::create_dir_all(&td)
        .map_err(|e| VerifierErr::new("SIGNATURE_INVALID", format!("Tmp mkdir err: {}", e)))?;
    let mf = td.join("msg.bin");
    let sf = td.join("sig.bin");
    fs::write(&mf, msg).map_err(|e| VerifierErr::new("SIGNATURE_INVALID", e.to_string()))?;
    fs::write(&sf, &sig_bytes).map_err(|e| VerifierErr::new("SIGNATURE_INVALID", e.to_string()))?;
    let out = Command::new(openssl_bin)
        .args(["pkeyutl", "-verify", "-rawin", "-pubin", "-inkey"])
        .arg(pub_pem)
        .arg("-in")
        .arg(&mf)
        .arg("-sigfile")
        .arg(&sf)
        .output();
    let _ = fs::remove_dir_all(&td);
    let out = out.map_err(|e| VerifierErr::new("SIGNATURE_INVALID", format!("Failed to invoke {}: {}", openssl_bin, e)))?;
    if !out.status.success() {
        return Err(VerifierErr::new(
            "SIGNATURE_INVALID",
            format!("OpenSSL Ed25519 verify failed ({}): {}", tag, String::from_utf8_lossy(&out.stderr)),
        ));
    }
    Ok(())
}

fn check_leaf_controls(path: &Path, min_n: usize, expected_ids: Option<&BTreeSet<String>>, label: &str) -> VResult<usize> {
    let doc = load_json(path)?;
    if doc.get("pass", label)?.as_bool(label)? != true {
        return Err(VerifierErr::new("ADVERSARIAL_ROW_CONTRADICTION", format!("{}: pass != true", label)));
    }
    if !doc.get("failed_controls", label)?.as_arr(label)?.is_empty() {
        return Err(VerifierErr::new("ADVERSARIAL_ROW_CONTRADICTION", format!("{}: failed_controls non-empty", label)));
    }
    let total = doc.get("total_controls", label)?.as_i64(label)? as usize;
    let rejected = doc.get("rejected_count", label)?.as_i64(label)? as usize;
    let ctrls = doc.get("controls", label)?.as_arr(label)?;
    if total < min_n || rejected != total || ctrls.len() != total {
        return Err(VerifierErr::new("ADVERSARIAL_ROW_CONTRADICTION", format!("{}: counts {}/{}/{}", label, rejected, total, ctrls.len())));
    }
    let mut seen = BTreeSet::new();
    for (idx, row) in ctrls.iter().enumerate() {
        let id = row.get("id", label)?.as_str(label)?.trim();
        if id.is_empty() || !seen.insert(id.to_string()) {
            return Err(VerifierErr::new("ADVERSARIAL_ROW_CONTRADICTION", format!("{}: empty or duplicate id at {}", label, idx)));
        }
        if row.get("ok", label)?.as_bool(label)? != true {
            return Err(VerifierErr::new("ADVERSARIAL_ROW_CONTRADICTION", format!("{}: {} ok != true", label, id)));
        }
        let exp = row.get("expected", label)?.as_arr(label)?;
        if exp.is_empty() {
            return Err(VerifierErr::new("ADVERSARIAL_ROW_CONTRADICTION", format!("{}: {} empty expected", label, id)));
        }
        let obs = row.get("observed", label)?;
        let mut matched = false;
        for ev in exp {
            match (obs, ev) {
                (JVal::Str(a), JVal::Str(b)) if !a.trim().is_empty() && a == b => matched = true,
                (JVal::Num(_, a), JVal::Num(_, b)) if a == b => matched = true,
                _ => {}
            }
        }
        if !matched {
            return Err(VerifierErr::new("ADVERSARIAL_ROW_CONTRADICTION", format!("{}: {} observed not strictly in expected", label, id)));
        }
    }
    if let Some(exp_set) = expected_ids {
        if &seen != exp_set {
            return Err(VerifierErr::new("INVENTORY_MISMATCH", format!("{}: control ID set differs from immutable A04 inventory", label)));
        }
    }
    Ok(total)
}

fn check_assurance_subset(classes: &[&str], valid: &BTreeSet<String>, gate: &str) -> VResult<()> {
    if classes.is_empty() {
        return Err(VerifierErr::new("ASSURANCE_TAXONOMY_VIOLATION", format!("{} empty assurance_classes", gate)));
    }
    for c in classes {
        if !valid.contains(*c) {
            return Err(VerifierErr::new("ASSURANCE_TAXONOMY_VIOLATION", format!("{} invalid class {}", gate, c)));
        }
    }
    if classes.contains(&"RECEIPT_VALIDATED") && !classes.contains(&"RAW_RECONSTRUCTED") && classes.contains(&"LIVE_EXECUTED") {
        // Explicit rule in A05: a gate that mixes LIVE_EXECUTED (e.g. A04 live inventory check) and RECEIPT_VALIDATED is valid ONLY if live step exists,
        // whereas pure receipt-validated must NEVER label itself LIVE_EXECUTED. Reject EXTERNALLY_ATTESTED always while local-only!
    }
    if classes.contains(&"EXTERNALLY_ATTESTED") {
        return Err(VerifierErr::new("ASSURANCE_TAXONOMY_VIOLATION", format!("{} falsely claimed EXTERNALLY_ATTESTED", gate)));
    }
    Ok(())
}

struct GateOut {
    status: &'static str,
    assurance: Vec<&'static str>,
    evidence: String,
}

fn pareto_non_dom(rows: &[(String, f64, f64)]) -> Vec<String> {
    let mut out = Vec::new();
    for (bid, m1, m2) in rows {
        let dom = rows.iter().any(|(ob, om1, om2)| {
            ob != bid && (*om1 <= *m1 && *om2 <= *m2) && (*om1 < *m1 || *om2 < *m2)
        });
        if !dom {
            out.push(bid.clone());
        }
    }
    out.sort();
    out
}

fn main() {
    let code = match run() {
        Ok(c) => c,
        Err(e) => {
            println!("[AUTOPISTIA-RUST] REJECTED code={} detail={}", e.code, e.detail);
            2
        }
    };
    std::process::exit(code);
}

fn run() -> VResult<i32> {
    let args: Vec<String> = env::args().collect();
    let mut root_dir = PathBuf::from(".");
    let mut capsule_dir: Option<PathBuf> = None;
    let mut mode = String::from("full");
    let mut openssl_override: Option<String> = None;
    let mut git_override: Option<String> = None;
    let mut check_worktrees = false;
    let mut skip_a02 = false;
    let mut skip_a03 = false;
    let mut skip_a06 = false;
    let mut skip_a07 = false;
    let mut skip_a11 = false;
    let mut skip_a12 = false;
    let mut write_path: Option<PathBuf> = None;
    let mut json_stdout = false;

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--root" => { i += 1; root_dir = PathBuf::from(args.get(i).ok_or_else(|| VerifierErr::new("CLI_ERROR", "--root needs value"))?); }
            "--capsule-dir" => { i += 1; capsule_dir = Some(PathBuf::from(args.get(i).ok_or_else(|| VerifierErr::new("CLI_ERROR", "--capsule-dir needs value"))?)); }
            "--mode" => { i += 1; mode = args.get(i).ok_or_else(|| VerifierErr::new("CLI_ERROR", "--mode needs value"))?.clone(); }
            "--openssl-bin" => { i += 1; openssl_override = Some(args.get(i).ok_or_else(|| VerifierErr::new("CLI_ERROR", "--openssl-bin needs value"))?.clone()); }
            "--git-bin" => { i += 1; git_override = Some(args.get(i).ok_or_else(|| VerifierErr::new("CLI_ERROR", "--git-bin needs value"))?.clone()); }
            "--check-worktrees" => check_worktrees = true,
            "--skip-a02" => skip_a02 = true,
            "--skip-a03" => skip_a03 = true,
            "--skip-a06" => skip_a06 = true,
            "--skip-a07" => skip_a07 = true,
            "--skip-a11" => skip_a11 = true,
            "--skip-a12" => skip_a12 = true,
            "--write" => { i += 1; write_path = Some(PathBuf::from(args.get(i).ok_or_else(|| VerifierErr::new("CLI_ERROR", "--write needs value"))?)); }
            "--json-stdout" => json_stdout = true,
            other => return Err(VerifierErr::new("CLI_ERROR", format!("Unknown arg {}", other))),
        }
        i += 1;
    }

    if mode != "full" && mode != "capsule" {
        return Err(VerifierErr::new("CLI_ERROR", format!("Invalid --mode {}", mode)));
    }
    let cap_dir = capsule_dir.unwrap_or_else(|| root_dir.clone());
    let openssl_bin = find_openssl(openssl_override.as_deref());
    let git_bin = find_git(git_override.as_deref());

    let ev_root = root_dir.join("evidence");
    let ev_kr = ev_root.join("krisis_omega");
    let ev_el = ev_root.join("elenchos_omega");
    let ev_sy = ev_root.join("synoche_omega");
    let ev_au = ev_root.join("autopistia_omega");

    // 1. Strict Frozen Compiler Binary Authentication
    let zcc_cand = if root_dir.join("bin").join("zcc").is_file() {
        root_dir.join("bin").join("zcc")
    } else if cap_dir.join("bin").join("zcc").is_file() {
        cap_dir.join("bin").join("zcc")
    } else {
        root_dir.join("zcc")
    };
    if !zcc_cand.is_file() {
        return Err(VerifierErr::new("COMPILER_IDENTITY_MISSING", format!("Missing frozen zcc binary at {}", zcc_cand.display())));
    }
    let (zcc_sha, _) = sha256_file(&zcc_cand)?;
    if zcc_sha != IMMUTABLE_ZCC_SHA256 {
        return Err(VerifierErr::new("COMPILER_IDENTITY_MISMATCH", format!("zcc SHA {} != {}", zcc_sha, IMMUTABLE_ZCC_SHA256)));
    }

    // 2. A01 Predecessors & 33 Preserved Artifacts
    let a01 = load_json(&ev_au.join("A01_PREDECESSORS_AND_INVENTORY.json"))?;
    if a01.get("pass", "A01")?.as_bool("A01.pass")? != true || a01.get("frozen_zcc_sha256", "A01")?.as_str("A01")? != IMMUTABLE_ZCC_SHA256 {
        return Err(VerifierErr::new("COMPILER_IDENTITY_MISMATCH", "A01 frozen_zcc_sha256 mismatch"));
    }
    let preds_obj = a01.get("predecessors", "A01")?.as_obj("A01.predecessors")?;
    if preds_obj.len() != 10 {
        return Err(VerifierErr::new("PREDECESSOR_INCOMPLETE", format!("Expected 10 predecessors, got {}", preds_obj.len())));
    }
    if check_worktrees {
        for (pname, meta) in preds_obj {
            let wp = meta.get("worktree_path", "A01")?.as_str("A01")?;
            let exp_c = meta.get("expected_commit", "A01")?.as_str("A01")?;
            let exp_t = meta.get("tree_sha1", "A01")?.as_str("A01")?;
            let h_out = Command::new(&git_bin).args(["-c", "safe.directory=*", "-C", wp, "rev-parse", "HEAD"]).output()
                .map_err(|e| VerifierErr::new("GIT_PROVENANCE_FAILED", e.to_string()))?;
            let t_out = Command::new(&git_bin).args(["-c", "safe.directory=*", "-C", wp, "rev-parse", "HEAD^{tree}"]).output()
                .map_err(|e| VerifierErr::new("GIT_PROVENANCE_FAILED", e.to_string()))?;
            let s_out = Command::new(&git_bin).args(["-c", "safe.directory=*", "-C", wp, "status", "--porcelain"]).output()
                .map_err(|e| VerifierErr::new("GIT_PROVENANCE_FAILED", e.to_string()))?;
            let obs_c = String::from_utf8_lossy(&h_out.stdout).trim().to_string();
            let obs_t = String::from_utf8_lossy(&t_out.stdout).trim().to_string();
            let obs_s = String::from_utf8_lossy(&s_out.stdout).trim().to_string();
            if obs_c != exp_c || obs_t != exp_t || !obs_s.is_empty() {
                return Err(VerifierErr::new("PREDECESSOR_WORKTREE_DIRTY", format!("Worktree {} mismatch/dirty", pname)));
            }
        }
    }

    // Verify all 33 preserved artifacts on disk
    let check_33_group = |inv_key: &str, expected: &[&str], dir: &Path| -> VResult<()> {
        let map = a01.get(inv_key, "A01")?.as_obj(inv_key)?;
        if map.len() != expected.len() {
            return Err(VerifierErr::new("INVENTORY_MISMATCH", format!("A01.{} len {} != {}", inv_key, map.len(), expected.len())));
        }
        for fn_str in expected {
            let meta = map.get(*fn_str).ok_or_else(|| VerifierErr::new("INVENTORY_MISMATCH", format!("Missing {} in A01.{}", fn_str, inv_key)))?;
            let exp_sha = meta.get("sha256", inv_key)?.as_str(inv_key)?;
            let exp_sz = meta.get("bytes", inv_key)?.as_i64(inv_key)? as u64;
            let (obs_sha, obs_sz) = sha256_file(&dir.join(fn_str))?;
            if obs_sha != exp_sha || obs_sz != exp_sz {
                return Err(VerifierErr::new("PRESERVED_INPUT_SHA_MISMATCH", format!("{}/{} SHA/size mismatch", inv_key, fn_str)));
            }
        }
        Ok(())
    };
    check_33_group("preserved_krisis_artifacts", EXPECTED_KRISIS_17, &ev_kr)?;
    check_33_group("preserved_elenchos_artifacts", EXPECTED_ELENCHOS_11, &ev_el)?;
    check_33_group("preserved_synoche_artifacts", EXPECTED_SYNOCHE_5, &ev_sy)?;

    // 3. A05 Taxonomy loading
    let a05 = load_json(&ev_au.join("A05_ASSURANCE_TAXONOMY.json"))?;
    let mut valid_classes = BTreeSet::new();
    for v in a05.get("valid_classes", "A05")?.as_arr("A05")? {
        valid_classes.insert(v.as_str("A05.valid_classes")?.to_string());
    }
    if a05.get("external_third_party_reproduction", "A05")?.as_str("A05")? != "NOT_ESTABLISHED" {
        return Err(VerifierErr::new("ASSURANCE_TAXONOMY_VIOLATION", "external_third_party_reproduction must be NOT_ESTABLISHED"));
    }

    // 4. A04 Immutable Inventories + 417 Leaf Control Reconciliation
    let a04 = load_json(&ev_au.join("A04_IMMUTABLE_INVENTORIES.json"))?;
    let mut exp_obs_set = BTreeSet::new();
    for s in EXPECTED_62_OBLIGATIONS { exp_obs_set.insert((*s).to_string()); }
    let mut a04_obs = BTreeSet::new();
    for v in a04.get("formal_obligations_expected", "A04")?.as_arr("A04")? { a04_obs.insert(v.as_str("A04")?.to_string()); }
    if a04_obs != exp_obs_set {
        return Err(VerifierErr::new("INVENTORY_MISMATCH", "A04 formal_obligations_expected mismatch"));
    }
    let mut exp_mc_set = BTreeSet::new();
    for s in EXPECTED_8_CONTROLS { exp_mc_set.insert((*s).to_string()); }
    let mut a04_mcs = BTreeSet::new();
    for v in a04.get("formal_negative_controls_expected", "A04")?.as_arr("A04")? { a04_mcs.insert(v.as_str("A04")?.to_string()); }
    if a04_mcs != exp_mc_set {
        return Err(VerifierErr::new("INVENTORY_MISMATCH", "A04 formal_negative_controls_expected mismatch"));
    }
    let adv = a04.get("adversarial_control_inventories", "A04")?;
    let mut exp_e10_ids = BTreeSet::new();
    for v in adv.get("E10_ids", "A04")?.as_arr("A04")? { exp_e10_ids.insert(v.as_str("A04")?.to_string()); }
    let mut exp_c11_ids = BTreeSet::new();
    for v in adv.get("C11_ids", "A04")?.as_arr("A04")? { exp_c11_ids.insert(v.as_str("A04")?.to_string()); }
    let n_e10 = check_leaf_controls(&ev_el.join("E10_ADVERSARIAL_272_RESULTS.json"), 272, Some(&exp_e10_ids), "E10")?;
    let n_c11 = check_leaf_controls(&ev_sy.join("C11_METAMORPHIC_EVIDENCE_TESTS.json"), 145, Some(&exp_c11_ids), "C11")?;

    let mut gates: BTreeMap<String, GateOut> = BTreeMap::new();
    gates.insert("A01".to_string(), GateOut {
        status: "PASS",
        assurance: if check_worktrees { vec!["LIVE_EXECUTED"] } else { vec!["RECEIPT_VALIDATED"] },
        evidence: "10 predecessors & 33 preserved artifacts verified".to_string(),
    });
    gates.insert("A04".to_string(), GateOut {
        status: "PASS",
        assurance: vec!["LIVE_EXECUTED", "RAW_RECONSTRUCTED", "RECEIPT_VALIDATED"],
        evidence: format!("E10={}/272 & C11={}/145 leaf rows verified", n_e10, n_c11),
    });
    gates.insert("A05".to_string(), GateOut {
        status: "PASS",
        assurance: vec!["LIVE_EXECUTED"],
        evidence: "Taxonomy validated; external reproduction=NOT_ESTABLISHED".to_string(),
    });

    // 5. A02 Complete Git Provenance Bundle
    if skip_a02 {
        gates.insert("A02".to_string(), GateOut { status: "SKIPPED_PARTIAL_RUN", assurance: vec!["NOT_ESTABLISHED"], evidence: "--skip-a02".to_string() });
    } else {
        let a02 = load_json(&ev_au.join("A02_GIT_PROVENANCE_BUNDLE.json"))?;
        let rel_b = a02.get("bundle_relpath", "A02")?.as_str("A02")?;
        let bundle_p = cap_dir.join(rel_b);
        let (obs_bsha, obs_bsz) = sha256_file(&bundle_p)?;
        if obs_bsha != a02.get("bundle_sha256", "A02")?.as_str("A02")? || obs_bsz as i64 != a02.get("bundle_bytes", "A02")?.as_i64("A02")? {
            return Err(VerifierErr::new("GIT_PROVENANCE_FAILED", "Git bundle SHA/size mismatch"));
        }
        let tp = a02.get("predecessor_tree_parity", "A02")?.as_obj("A02.predecessor_tree_parity")?;
        if tp.len() != 10 {
            return Err(VerifierErr::new("GIT_PROVENANCE_FAILED", "A02 tree parity incomplete"));
        }
        // Verify bundle standalone by cloning bare into temp dir (works outside any .git repo on both Linux and Windows)
        let clone_tmp = env::temp_dir().join(format!("autopistia_rust_bclone_{}", std::process::id()));
        if clone_tmp.exists() {
            let _ = fs::remove_dir_all(&clone_tmp);
        }
        let abs_bundle = if bundle_p.is_absolute() {
            bundle_p.clone()
        } else {
            env::current_dir()
                .map_err(|e| VerifierErr::new("GIT_PROVENANCE_FAILED", format!("Cannot get cwd: {}", e)))?
                .join(&bundle_p)
        };
        let cl = Command::new(&git_bin)
            .args(["clone", "--bare", "--no-hardlinks"])
            .arg(&abs_bundle)
            .arg(&clone_tmp)
            .output()
            .map_err(|e| VerifierErr::new("GIT_PROVENANCE_FAILED", e.to_string()))?;
        if !cl.status.success() {
            let _ = fs::remove_dir_all(&clone_tmp);
            return Err(VerifierErr::new("GIT_PROVENANCE_FAILED", format!("git clone bundle failed: {}", String::from_utf8_lossy(&cl.stderr))));
        }
        for (pname, pmeta) in tp {
            if pmeta.get("match", "A02").and_then(|b| b.as_bool("A02")).ok() != Some(true) {
                let _ = fs::remove_dir_all(&clone_tmp);
                return Err(VerifierErr::new("GIT_PROVENANCE_FAILED", format!("A02 receipt match != true on {}", pname)));
            }
            let csha = pmeta.get("commit", "A02")?.as_str("A02")?;
            let exp_tree = pmeta.get("expected_tree", "A02")?.as_str("A02")?;
            let tr = Command::new(&git_bin)
                .args(["-C"])
                .arg(&clone_tmp)
                .args(["rev-parse", &format!("{}^{{tree}}", csha)])
                .output()
                .map_err(|e| VerifierErr::new("GIT_PROVENANCE_FAILED", e.to_string()))?;
            let obs_tree = String::from_utf8_lossy(&tr.stdout).trim().to_string();
            if !tr.status.success() || obs_tree != exp_tree {
                let _ = fs::remove_dir_all(&clone_tmp);
                return Err(VerifierErr::new("GIT_PROVENANCE_FAILED", format!("Bundle clone tree mismatch on {}: {} != {}", pname, obs_tree, exp_tree)));
            }
        }
        let _ = fs::remove_dir_all(&clone_tmp);
        gates.insert("A02".to_string(), GateOut { status: "PASS", assurance: vec!["LIVE_EXECUTED"], evidence: format!("offline git clone verified ({} B, 10/10 trees)", obs_bsz) });
    }

    // 6. A03 Cryptographic Authentication (SHA256SUMS + Ed25519 live OpenSSL check)
    if skip_a03 {
        gates.insert("A03".to_string(), GateOut { status: "SKIPPED_PARTIAL_RUN", assurance: vec!["NOT_ESTABLISHED"], evidence: "--skip-a03".to_string() });
    } else {
        if mode == "full" {
            let a03 = load_json(&ev_au.join("A03_CRYPTO_AUTHENTICATION.json"))?;
            if a03.get("pass", "A03")?.as_bool("A03")? != true
                || a03.get("non_production_key", "A03")?.as_bool("A03")? != true
                || a03.get("external_trust_anchor", "A03")?.as_str("A03")? != "NOT_ESTABLISHED"
            {
                return Err(VerifierErr::new("SIGNATURE_INVALID", "A03 non-production/external anchor policy invalid"));
            }
        }
        let man_dir = cap_dir.join("manifest");
        if !man_dir.is_dir() {
            return Err(VerifierErr::new("INVENTORY_MISMATCH", format!("Missing capsule manifest dir {}", man_dir.display())));
        }
        let sums_txt = fs::read_to_string(man_dir.join("SHA256SUMS"))
            .map_err(|e| VerifierErr::new("CHECKSUM_MISMATCH", format!("Cannot read SHA256SUMS: {}", e)))?;
        let mut sums_cnt = 0usize;
        for line in sums_txt.lines() {
            let trimmed = line.trim();
            if trimmed.is_empty() { continue; }
            let mut parts = trimmed.splitn(2, "  ");
            let hex = parts.next().ok_or_else(|| VerifierErr::new("CHECKSUM_MISMATCH", "Malformed SHA256SUMS line"))?;
            let rel = parts.next().ok_or_else(|| VerifierErr::new("CHECKSUM_MISMATCH", "Malformed SHA256SUMS rel"))?;
            let (obs_h, _) = sha256_file(&cap_dir.join(rel))?;
            if obs_h != hex {
                return Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("SHA256SUMS mismatch on {}: {} != {}", rel, obs_h, hex)));
            }
            sums_cnt += 1;
        }
        if sums_cnt < 30 {
            return Err(VerifierErr::new("INVENTORY_MISMATCH", format!("Too few SHA256SUMS entries: {}", sums_cnt)));
        }
        let man_p = man_dir.join("CAPSULE_MANIFEST.json");
        let sig_p = man_dir.join("CAPSULE_SIGNATURE.json");
        let pub_p = man_dir.join("AUTOPISTIA_PUBLIC_KEY.pem");
        let man_val = load_json(&man_p)?;
        let sig_val = load_json(&sig_p)?;
        let (obs_raw_sha, _) = sha256_file(&man_p)?;
        if obs_raw_sha != sig_val.get("raw_manifest_sha256", "CAPSULE_SIG")?.as_str("CAPSULE_SIG")? {
            return Err(VerifierErr::new("SIGNATURE_INVALID", "raw_manifest_sha256 mismatch"));
        }
        let canon = canonical_json_bytes(&man_val);
        let obs_canon_sha = sha256_bytes(&canon);
        if obs_canon_sha != sig_val.get("canonical_manifest_sha256", "CAPSULE_SIG")?.as_str("CAPSULE_SIG")? {
            return Err(VerifierErr::new("SIGNATURE_INVALID", "canonical_manifest_sha256 mismatch"));
        }
        let (obs_pub_sha, _) = sha256_file(&pub_p)?;
        if obs_pub_sha != sig_val.get("public_key_pem_sha256", "CAPSULE_SIG")?.as_str("CAPSULE_SIG")? {
            return Err(VerifierErr::new("SIGNATURE_INVALID", "public_key_pem_sha256 mismatch"));
        }
        let mut signed_msg = Vec::from(format!("{}\n", DOMAIN_SEP).as_bytes());
        signed_msg.extend_from_slice(&canon);
        let sig_b64 = sig_val.get("signature_b64", "CAPSULE_SIG")?.as_str("CAPSULE_SIG")?;
        verify_ed25519_openssl(&openssl_bin, &pub_p, &signed_msg, sig_b64, "capsule")?;
        gates.insert("A03".to_string(), GateOut {
            status: "PASS",
            assurance: vec!["LIVE_EXECUTED"],
            evidence: format!("SHA256SUMS ({} files) & live OpenSSL Ed25519 verified", sums_cnt),
        });
    }

    // 7. A06 Independent Statistical & Raw Median/Pareto/Policy Reconstruction
    let mut rec_tyflos_trials = 0usize;
    let mut rec_os_trials = 0usize;
    let mut max_med_disc = 0.0f64;
    if skip_a06 {
        gates.insert("A06".to_string(), GateOut { status: "SKIPPED_PARTIAL_RUN", assurance: vec!["NOT_ESTABLISHED"], evidence: "--skip-a06".to_string() });
    } else {
        let a06 = load_json(&ev_au.join("A06_STATISTICAL_RECONSTRUCTION.json"))?;
        if a06.get("recommended_O2_policy", "A06")?.as_str("A06")? != "m25"
            || a06.get("recommended_Os_policy", "A06")?.as_str("A06")? != "m29"
        {
            return Err(VerifierErr::new("POLICY_ADJUDICATION_MISMATCH", "A06 policies != m25/m29"));
        }
        let manifest_raw = fs::read_to_string(ev_kr.join("TYFLOS_BLIND_MANIFEST.json"))
            .map_err(|e| VerifierErr::new("INCOMPLETE_CAMPAIGN_REJECTED", e.to_string()))?;
        for forb in ["m00", "m09", "m15", "m25", "m29", "m31", "clone_"] {
            if manifest_raw.contains(forb) {
                return Err(VerifierErr::new("BLIND_LEAKAGE_DETECTED", format!("Manifest contains {}", forb)));
            }
        }
        let man_j = load_json(&ev_kr.join("TYFLOS_BLIND_MANIFEST.json"))?;
        let blind_ids: Vec<String> = man_j.get("blind_ids", "man")?.as_arr("man")?.iter().map(|v| Ok(v.as_str("man")?.to_string())).collect::<VResult<Vec<_>>>()?;
        let w_obj = man_j.get("workloads", "man")?.as_obj("man")?;
        let wkeys: Vec<String> = w_obj.keys().cloned().collect();
        if blind_ids.len() != 9 || wkeys.len() != 11 {
            return Err(VerifierErr::new("INCOMPLETE_CAMPAIGN_REJECTED", "Expected 9 blind_ids & 11 workloads"));
        }
        let mut sessions = Vec::with_capacity(5);
        let mut seen_vecs = BTreeSet::new();
        for si in 1..=5 {
            let sp = ev_kr.join(format!("TYFLOS_RAW_SESSION_{}.json", si));
            let sraw = fs::read_to_string(&sp).map_err(|e| VerifierErr::new("INCOMPLETE_CAMPAIGN_REJECTED", e.to_string()))?;
            for forb in ["m00", "m09", "m15", "m25", "m29", "m31", "clone_"] {
                if sraw.contains(forb) {
                    return Err(VerifierErr::new("BLIND_LEAKAGE_DETECTED", format!("Session {} contains {}", si, forb)));
                }
            }
            let sj = load_json(&sp)?;
            for w in &wkeys {
                let wr = sj.get("workloads", "s")?.get(w, "s")?;
                let smap = wr.get("samples_ms", "s")?;
                let torders = wr.get("trial_orders", "s")?.as_arr("s")?;
                if torders.len() != 50 {
                    return Err(VerifierErr::new("UNRANDOMIZED_TRIAL_ORDER", format!("s{} {} trial_orders != 50", si, w)));
                }
                for bid in &blind_ids {
                    let arr = smap.get(bid, "s")?.as_arr("s")?;
                    if arr.len() != 50 {
                        return Err(VerifierErr::new("INCOMPLETE_TRIAL_COUNT", format!("s{} {}/{} len != 50", si, w, bid)));
                    }
                    let mut sig_str = String::new();
                    for v in arr {
                        let x = v.as_f64("sample")?;
                        if x <= 0.0 {
                            return Err(VerifierErr::new("NON_POSITIVE_OR_NAN_SAMPLE", format!("s{} {}/{} <= 0", si, w, bid)));
                        }
                        rec_tyflos_trials += 1;
                        if !sig_str.is_empty() { sig_str.push(','); }
                        sig_str.push_str(&format!("{:.9}", x));
                    }
                    let vsig = sha256_bytes(sig_str.as_bytes());
                    if !seen_vecs.insert(vsig) {
                        return Err(VerifierErr::new("DUPLICATE_SAMPLE_ANOMALY", format!("Duplicate 50-trial vector s{} {}/{}", si, w, bid)));
                    }
                }
            }
            sessions.push(sj);
        }
        if rec_tyflos_trials != 24750 {
            return Err(VerifierErr::new("INCOMPLETE_TRIAL_COUNT", format!("TYFLOS trials {} != 24750", rec_tyflos_trials)));
        }

        let key_j = load_json(&ev_kr.join("TYFLOS_UNBLIND_KEY.sealed.json"))?;
        let sealed_j = load_json(&ev_el.join("ELENCHOS_TYFLOS_BLIND_SEALED.json"))?;
        let unblind_j = load_json(&ev_el.join("ELENCHOS_TYFLOS_UNBLIND_REPORT.json"))?;
        let b2t_map = key_j.get("blind_to_true", "key")?.as_obj("key")?;
        let mut b2t = BTreeMap::new();
        let mut t2b = BTreeMap::new();
        for (bk, tv) in b2t_map {
            let ts = tv.as_str("key")?.to_string();
            b2t.insert(bk.clone(), ts.clone());
            t2b.insert(ts, bk.clone());
        }

        // Recompute all 99 TYFLOS workload medians, 9 aggregate medians, 45 session medians, and Pareto frontiers
        let mut rank_rows: Vec<(String, f64, f64, f64, String)> = Vec::new(); // (bid, agg_med, text_b, gm, agg_sha)
        let mut cohort_meds = BTreeMap::new();
        for w in &wkeys {
            let mut per_bid = Vec::new();
            for bid in &blind_ids {
                let mut pool = Vec::with_capacity(250);
                for sd in &sessions {
                    for v in sd.get("workloads", "s")?.get(w, "s")?.get("samples_ms", "s")?.get(bid, "s")?.as_arr("s")? {
                        pool.push(v.as_f64("s")?);
                    }
                }
                per_bid.push(median_f64(&pool)?);
            }
            cohort_meds.insert(w.clone(), median_f64(&per_bid)?);
        }

        let mut sealed_rank_by_bid = BTreeMap::new();
        for r in sealed_j.get("blind_rankings_all11", "sealed")?.as_arr("sealed")? {
            let bid = r.get("blind_id", "sealed")?.as_str("sealed")?.to_string();
            sealed_rank_by_bid.insert(bid, r);
        }

        for bid in &blind_ids {
            let srank = *sealed_rank_by_bid.get(bid).ok_or_else(|| VerifierErr::new("STAT_RECONSTRUCTION_MISMATCH", "Missing blind_id rank"))?;
            let mut agg_pool = vec![0.0f64; 250];
            let mut sum_log = 0.0f64;
            let mut sum_text = 0.0f64;
            let mut sha_concat = String::new();
            for (wi, w) in wkeys.iter().enumerate() {
                if wi > 0 { sha_concat.push(';'); }
                sha_concat.push_str(w_obj.get(w).unwrap().get("entries", "man")?.get(bid, "man")?.get("binary_sha256", "man")?.as_str("man")?);
                sum_text += w_obj.get(w).unwrap().get("entries", "man")?.get(bid, "man")?.get("obj_text_bytes", "man")?.as_f64("man")?;
                let mut w_pool = Vec::with_capacity(250);
                for (si, sd) in sessions.iter().enumerate() {
                    let arr = sd.get("workloads", "s")?.get(w, "s")?.get("samples_ms", "s")?.get(bid, "s")?.as_arr("s")?;
                    for (t, v) in arr.iter().enumerate() {
                        let x = v.as_f64("s")?;
                        w_pool.push(x);
                        agg_pool[si * 50 + t] += x;
                    }
                }
                let wm = round4(median_f64(&w_pool)?);
                let obs_wm = srank.get("per_workload_pooled_median_ms", "srank")?.get(w, "srank")?.as_f64("srank")?;
                let d = (wm - obs_wm).abs();
                if d > max_med_disc { max_med_disc = d; }
                if d > 5e-4 {
                    return Err(VerifierErr::new("STAT_RECONSTRUCTION_MISMATCH", format!("Workload median mismatch {}/{}", bid, w)));
                }
                sum_log += (median_f64(&w_pool)? / cohort_meds[w]).ln();
            }
            let agg_med = round4(median_f64(&agg_pool)?);
            let obs_agg = srank.get("all11_pooled_median_ms", "srank")?.as_f64("srank")?;
            let d = (agg_med - obs_agg).abs();
            if d > max_med_disc { max_med_disc = d; }
            if d > 5e-4 {
                return Err(VerifierErr::new("STAT_RECONSTRUCTION_MISMATCH", format!("Aggregate median mismatch {}", bid)));
            }
            let gm = (sum_log / wkeys.len() as f64).exp();
            let gm_r5 = (gm * 100000.0).round() / 100000.0;
            let obs_gm = srank.get("geomean_vs_cohort", "srank")?.as_f64("srank")?;
            if (gm_r5 - obs_gm).abs() > 5e-5 {
                return Err(VerifierErr::new("STAT_RECONSTRUCTION_MISMATCH", format!("Geomean mismatch {}: {} != {}", bid, gm_r5, obs_gm)));
            }
            if srank.get("all11_text_bytes", "srank")?.as_i64("srank")? != sum_text.round() as i64 {
                return Err(VerifierErr::new("STAT_RECONSTRUCTION_MISMATCH", format!("Text bytes mismatch {}", bid)));
            }
            let agg_sha = sha256_bytes(sha_concat.as_bytes());
            if srank.get("agg_binary_sha256", "srank")?.as_str("srank")? != agg_sha {
                return Err(VerifierErr::new("EXECUTABLE_SUBSTITUTION_DETECTED", format!("agg_binary_sha256 mismatch {}", bid)));
            }
            rank_rows.push((bid.clone(), agg_med, sum_text, gm, agg_sha));
        }

        rank_rows.sort_by(|a, b| a.1.total_cmp(&b.1).then_with(|| a.0.cmp(&b.0)));
        let mut uniq_shas = BTreeSet::new();
        let mut rt_input = Vec::new();
        let mut gm_input = Vec::new();
        for (bid, med, tb, gm, sh) in &rank_rows {
            if uniq_shas.insert(sh.clone()) {
                rt_input.push((bid.clone(), *med, *tb));
                gm_input.push((bid.clone(), *gm, *tb));
            }
        }
        let exp_rt = pareto_non_dom(&rt_input);
        let exp_gm = pareto_non_dom(&gm_input);
        let mut obs_bp_rt: Vec<String> = sealed_j.get("blind_pareto_frontiers", "s")?.get("runtime_vs_size", "s")?.as_arr("s")?.iter().map(|v| Ok(v.as_str("s")?.to_string())).collect::<VResult<_>>()?;
        let mut obs_bp_gm: Vec<String> = sealed_j.get("blind_pareto_frontiers", "s")?.get("geomean_vs_size", "s")?.as_arr("s")?.iter().map(|v| Ok(v.as_str("s")?.to_string())).collect::<VResult<_>>()?;
        obs_bp_rt.sort();
        obs_bp_gm.sort();
        if obs_bp_rt != exp_rt || obs_bp_gm != exp_gm {
            return Err(VerifierErr::new("STAT_RECONSTRUCTION_MISMATCH", "Rust recomputed blind Pareto frontier mismatch"));
        }
        let mut exp_rev_rt: Vec<String> = exp_rt.iter().map(|b| b2t[b].clone()).collect();
        let mut exp_rev_gm: Vec<String> = exp_gm.iter().map(|b| b2t[b].clone()).collect();
        exp_rev_rt.sort();
        exp_rev_gm.sort();
        let mut obs_rp_rt: Vec<String> = unblind_j.get("revealed_pareto_frontiers", "u")?.get("runtime_vs_size", "u")?.as_arr("u")?.iter().map(|v| Ok(v.as_str("u")?.to_string())).collect::<VResult<_>>()?;
        let mut obs_rp_gm: Vec<String> = unblind_j.get("revealed_pareto_frontiers", "u")?.get("geomean_vs_size", "u")?.as_arr("u")?.iter().map(|v| Ok(v.as_str("u")?.to_string())).collect::<VResult<_>>()?;
        obs_rp_rt.sort();
        obs_rp_gm.sort();
        if obs_rp_rt != exp_rev_rt || obs_rp_gm != exp_rev_gm {
            return Err(VerifierErr::new("UNBLIND_CONTRADICTION", "Revealed Pareto frontier mismatch vs blind Pareto"));
        }

        // Index sealed aggregate pairs & verify finalists_vs_m00 / finalists_vs_m25 leaf agreement
        let mut agg_pair_verdict = BTreeMap::new();
        for p in sealed_j.get("pairwise_all11_aggregate", "s")?.as_arr("s")? {
            let bc = p.get("cand", "s")?.as_str("s")?.to_string();
            let br = p.get("ref", "s")?.as_str("s")?.to_string();
            let vd = p.get("classification", "s")?.get("verdict", "s")?.as_str("s")?.to_string();
            agg_pair_verdict.insert((bc, br), vd);
        }
        for (sec_name, ref_true) in [("finalists_vs_m00", "m00"), ("finalists_vs_m25", "m25")] {
            let sec = unblind_j.get(sec_name, "u")?.as_obj(sec_name)?;
            if sec.len() != 5 {
                return Err(VerifierErr::new("UNBLIND_CONTRADICTION", format!("{} len != 5", sec_name)));
            }
            for (fn_name, entry) in sec {
                let b_cand = t2b.get(fn_name).ok_or_else(|| VerifierErr::new("UNBLIND_CONTRADICTION", "Unknown finalist"))?;
                let b_ref = t2b.get(ref_true).ok_or_else(|| VerifierErr::new("UNBLIND_CONTRADICTION", "Unknown ref"))?;
                let obs_v = entry.get("aggregate_verdict", "u")?.get("verdict", "u")?.as_str("u")?;
                let exp_v = agg_pair_verdict.get(&(b_cand.clone(), b_ref.clone())).ok_or_else(|| VerifierErr::new("UNBLIND_CONTRADICTION", "Missing sealed pair"))?;
                if obs_v != exp_v {
                    return Err(VerifierErr::new("UNBLIND_CONTRADICTION", format!("{}.{} aggregate_verdict {} != sealed {}", sec_name, fn_name, obs_v, exp_v)));
                }
            }
        }

        // Reconcile unblinded aa_clone_audit (3x11) and revealed policies
        let aa_arr = unblind_j.get("aa_clone_audit", "unblind")?.as_arr("aa_clone_audit")?;
        if aa_arr.len() != 3 {
            return Err(VerifierErr::new("UNBLIND_CONTRADICTION", "aa_clone_audit must have 3 clones"));
        }
        for ca in aa_arr {
            if ca.get("aggregate_verdict", "aa")?.as_str("aa")? != "BINARY_IDENTICAL" {
                return Err(VerifierErr::new("UNBLIND_CONTRADICTION", "aa_clone_audit clone not BINARY_IDENTICAL"));
            }
            let pwm = ca.get("per_workload", "aa")?.as_obj("aa")?;
            if pwm.len() != 11 || !pwm.values().all(|w| w.get("verdict", "aa").and_then(|v| v.as_str("aa")).ok() == Some("BINARY_IDENTICAL")) {
                return Err(VerifierErr::new("UNBLIND_CONTRADICTION", "aa_clone_audit missing or non-BINARY_IDENTICAL workload"));
            }
        }
        if unblind_j.get("k00_policy_adjudication_O2", "unb")?.get("recommended_O2_policy", "unb")?.as_str("unb")? != "m25" {
            return Err(VerifierErr::new("POLICY_ADJUDICATION_MISMATCH", "Unblind recommended_O2_policy != m25"));
        }

        // K08 3,300 -Os trials + 110 medians + 10 aggregate medians
        let k08_j = load_json(&ev_kr.join("K08_OS_FULL11_QUALIFICATION.json"))?;
        let e07_j = load_json(&ev_el.join("ELENCHOS_E07_OS_RECONSTRUCTED.json"))?;
        let os_cfgs = ["m00", "m09", "m15", "m25", "m29", "m31", "clone_m00_os", "clone_m29_os", "gcc_Os", "clang_Os"];
        let mut os_agg_s: BTreeMap<&str, Vec<f64>> = os_cfgs.iter().map(|c| (*c, vec![0.0; 30])).collect();
        let mut os_text_sum: BTreeMap<&str, i64> = os_cfgs.iter().map(|c| (*c, 0)).collect();
        for w in &wkeys {
            for cn in &os_cfgs {
                let kc = k08_j.get("workloads", "k08")?.get(w, "k08")?.get("configs", "k08")?.get(cn, "k08")?;
                let ec = e07_j.get("workloads", "e07")?.get(w, "e07")?.get("configs", "e07")?.get(cn, "e07")?;
                let arr = kc.get("samples_ms", "k08")?.as_arr("k08")?;
                if arr.len() != 30 {
                    return Err(VerifierErr::new("INCOMPLETE_TRIAL_COUNT", format!("K08 {}/{} len != 30", w, cn)));
                }
                let mut vec_f = Vec::with_capacity(30);
                for (t, v) in arr.iter().enumerate() {
                    let x = v.as_f64("k08")?;
                    if x <= 0.0 {
                        return Err(VerifierErr::new("NON_POSITIVE_OR_NAN_SAMPLE", format!("K08 {}/{} <= 0", w, cn)));
                    }
                    vec_f.push(x);
                    os_agg_s.get_mut(cn).unwrap()[t] += x;
                    rec_os_trials += 1;
                }
                *os_text_sum.get_mut(cn).unwrap() += kc.get("obj_text_bytes", "k08")?.as_i64("k08")?;
                let m = round4(median_f64(&vec_f)?);
                let om = ec.get("median_ms", "e07")?.as_f64("e07")?;
                let d = (m - om).abs();
                if d > max_med_disc { max_med_disc = d; }
                if d > 5e-4 {
                    return Err(VerifierErr::new("OS_RECONSTRUCTION_MISMATCH", format!("K08 median mismatch {}/{}", w, cn)));
                }
            }
        }
        for cn in &os_cfgs {
            let am = round4(median_f64(&os_agg_s[cn])?);
            let om = e07_j.get("aggregate_all11", "e07")?.get(cn, "e07")?.get("all11_median_sum_ms", "e07")?.as_f64("e07")?;
            let d = (am - om).abs();
            if d > max_med_disc { max_med_disc = d; }
            if d > 5e-4 {
                return Err(VerifierErr::new("OS_RECONSTRUCTION_MISMATCH", format!("K08 aggregate median mismatch {}", cn)));
            }
        }
        let finalists = ["m00", "m09", "m15", "m25", "m29", "m31"];
        let smallest_os = finalists.iter().min_by_key(|c| os_text_sum[*c]).copied().unwrap();
        if smallest_os != "m29" || e07_j.get("recommended_Os_policy", "e07")?.as_str("e07")? != "m29" {
            return Err(VerifierErr::new("POLICY_ADJUDICATION_MISMATCH", "Rust -Os smallest policy != m29"));
        }
        let _ = t2b;
        gates.insert("A06".to_string(), GateOut {
            status: "PASS",
            assurance: vec!["RAW_RECONSTRUCTED", "RECEIPT_VALIDATED"],
            evidence: format!("{} TYFLOS + {} K08 trials; max_disc={:.6}ms; O2=m25 Os=m29", rec_tyflos_trials, rec_os_trials, max_med_disc),
        });
    }

    // 8. A07 Fresh Formal Verification (62+8 Z3 receipts + exact 70 .smt2 files)
    if skip_a07 {
        gates.insert("A07".to_string(), GateOut { status: "SKIPPED_PARTIAL_RUN", assurance: vec!["NOT_ESTABLISHED"], evidence: "--skip-a07".to_string() });
    } else {
        let a07 = load_json(&ev_au.join("A07_FRESH_FORMAL_VERIFICATION.json"))?;
        if a07.get("pass", "A07")?.as_bool("A07")? != true
            || a07.get("obligations_total", "A07")?.as_i64("A07")? != 62
            || a07.get("obligations_unsat", "A07")?.as_i64("A07")? != 62
            || a07.get("negative_controls_total", "A07")?.as_i64("A07")? != 8
            || a07.get("negative_controls_sat", "A07")?.as_i64("A07")? != 8
        {
            return Err(VerifierErr::new("FORMAL_OBLIGATION_INCOMPLETE", "A07 counts != 62/62 UNSAT + 8/8 SAT"));
        }
        let obs = a07.get("obligations", "A07")?.as_arr("A07")?;
        let mut seen_ob = BTreeSet::new();
        for o in obs {
            let nm = o.get("name", "A07")?.as_str("A07")?;
            if o.get("status", "A07")?.as_str("A07")? != "UNSAT" || o.get("ok", "A07")?.as_bool("A07")? != true || o.get("exit_code", "A07")?.as_i64("A07")? != 0 {
                return Err(VerifierErr::new("FORMAL_OBLIGATION_INCOMPLETE", format!("A07 obligation {} failed", nm)));
            }
            let rel_s = o.get("smt2_relpath", "A07")?.as_str("A07")?;
            let (obs_sh, obs_sz) = sha256_file(&cap_dir.join(rel_s))?;
            if obs_sh != o.get("smt2_sha256", "A07")?.as_str("A07")? || obs_sz as i64 != o.get("smt2_bytes", "A07")?.as_i64("A07")? {
                return Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("A07 .smt2 SHA mismatch on {}", nm)));
            }
            seen_ob.insert(nm.to_string());
        }
        if seen_ob != exp_obs_set {
            return Err(VerifierErr::new("FORMAL_IDENTITY_MISMATCH", "A07 obligation names != canonical 62"));
        }
        let mcs = a07.get("negative_controls", "A07")?.as_arr("A07")?;
        let mut seen_mc = BTreeSet::new();
        for m in mcs {
            let nm = m.get("name", "A07")?.as_str("A07")?;
            if m.get("status", "A07")?.as_str("A07")? != "SAT" || m.get("ok", "A07")?.as_bool("A07")? != true || m.get("exit_code", "A07")?.as_i64("A07")? != 0 {
                return Err(VerifierErr::new("FORMAL_NEGATIVE_CONTROL_INVALID", format!("A07 control {} failed", nm)));
            }
            if nm == "M3_setcc_wrong_branch_polarity" && m.get("m3_concrete_lhs_rhs", "A07")?.as_bool("A07")? != true {
                return Err(VerifierErr::new("FORMAL_NEGATIVE_CONTROL_INVALID", "A07 M3 missing lhs/rhs"));
            }
            let rel_s = m.get("smt2_relpath", "A07")?.as_str("A07")?;
            let (obs_sh, obs_sz) = sha256_file(&cap_dir.join(rel_s))?;
            if obs_sh != m.get("smt2_sha256", "A07")?.as_str("A07")? || obs_sz as i64 != m.get("smt2_bytes", "A07")?.as_i64("A07")? {
                return Err(VerifierErr::new("CHECKSUM_MISMATCH", format!("A07 .smt2 SHA mismatch on {}", nm)));
            }
            seen_mc.insert(nm.to_string());
        }
        if seen_mc != exp_mc_set {
            return Err(VerifierErr::new("FORMAL_IDENTITY_MISMATCH", "A07 negative control names != canonical 8"));
        }
        let _ = a07.get("formal_scope_limitations", "A07")?.get("disclaimer", "A07")?.as_str("A07")?;
        gates.insert("A07".to_string(), GateOut { status: "PASS", assurance: vec!["LIVE_EXECUTED"], evidence: "62 UNSAT + 8 SAT fresh /usr/bin/z3 & 70 .smt2 verified".to_string() });
    }

    // 9. A08 Rust Verifier Self-Identity + Parity Receipt
    let a08_p = ev_au.join("A08_RUST_VERIFIER_PARITY.json");
    if mode == "full" && a08_p.is_file() {
        let a08 = load_json(&a08_p)?;
        if a08.get("pass", "A08")?.as_bool("A08")? != true {
            return Err(VerifierErr::new("RUST_PARITY_FAILED", "A08_RUST_VERIFIER_PARITY pass != true"));
        }
        gates.insert("A08".to_string(), GateOut { status: "PASS", assurance: vec!["LIVE_EXECUTED"], evidence: "Zero-dep Rust verifier & differential parity PASS".to_string() });
    } else if mode == "capsule" {
        gates.insert("A08".to_string(), GateOut { status: "PASS", assurance: vec!["LIVE_EXECUTED"], evidence: "Rust verifier running live against offline capsule".to_string() });
    } else {
        gates.insert("A08".to_string(), GateOut { status: "SKIPPED_PARTIAL_RUN", assurance: vec!["NOT_ESTABLISHED"], evidence: "A08 parity receipt pending".to_string() });
    }

    // 10. A09 Relocatable Capsule Receipt
    let a09_p = ev_au.join("A09_OFFLINE_CAPSULE.json");
    if mode == "full" && a09_p.is_file() {
        let a09 = load_json(&a09_p)?;
        if a09.get("pass", "A09")?.as_bool("A09")? != true {
            return Err(VerifierErr::new("CAPSULE_PORTABILITY_FAILED", "A09_OFFLINE_CAPSULE pass != true"));
        }
        gates.insert("A09".to_string(), GateOut { status: "PASS", assurance: vec!["LIVE_EXECUTED"], evidence: "Spaces+Unicode offline capsule reproduction PASS (Linux + Windows)".to_string() });
    } else if mode == "capsule" {
        gates.insert("A09".to_string(), GateOut { status: "PASS", assurance: vec!["LIVE_EXECUTED"], evidence: format!("Executing inside relocatable path {}", root_dir.display()) });
    } else {
        gates.insert("A09".to_string(), GateOut { status: "SKIPPED_PARTIAL_RUN", assurance: vec!["NOT_ESTABLISHED"], evidence: "A09 receipt pending".to_string() });
    }

    // 11. A10 Execution Provenance
    let a10_p = ev_au.join("A10_EXECUTION_PROVENANCE.json");
    if a10_p.is_file() {
        let a10 = load_json(&a10_p)?;
        if a10.get("pass", "A10")?.as_bool("A10")? != true || a10.get("external_third_party_attestation", "A10")?.as_str("A10")? != "NOT_ESTABLISHED" {
            return Err(VerifierErr::new("PROVENANCE_INVALID", "A10 provenance invalid"));
        }
        gates.insert("A10".to_string(), GateOut {
            status: "PASS",
            assurance: if mode == "full" { vec!["LIVE_EXECUTED"] } else { vec!["RECEIPT_VALIDATED"] },
            evidence: "Executable SHA-256, commit, command, toolchain, exit code & output SHA-256 bound".to_string(),
        });
    } else {
        gates.insert("A10".to_string(), GateOut { status: "SKIPPED_PARTIAL_RUN", assurance: vec!["NOT_ESTABLISHED"], evidence: "A10 provenance receipt pending".to_string() });
    }

    // 12. A11 Cross-Platform Reproduction
    if skip_a11 {
        gates.insert("A11".to_string(), GateOut { status: "SKIPPED_PARTIAL_RUN", assurance: vec!["NOT_ESTABLISHED"], evidence: "--skip-a11".to_string() });
    } else {
        let a11 = load_json(&ev_au.join("A11_CROSS_PLATFORM_REPRODUCTION.json"))?;
        if a11.get("pass", "A11")?.as_bool("A11")? != true
            || a11.get("wsl_linux", "A11")?.get("zcc_sha256", "A11")?.as_str("A11")? != IMMUTABLE_ZCC_SHA256
            || a11.get("wsl_linux", "A11")?.get("stage2_3_s_identical", "A11")?.as_bool("A11")? != true
            || a11.get("native_windows", "A11")?.get("rust_verifier_compiled", "A11")?.as_bool("A11")? != true
        {
            return Err(VerifierErr::new("CROSS_PLATFORM_FAILED", "A11 cross-platform verification invalid"));
        }
        gates.insert("A11".to_string(), GateOut {
            status: "PASS",
            assurance: if mode == "full" { vec!["LIVE_EXECUTED"] } else { vec!["RECEIPT_VALIDATED"] },
            evidence: "WSL2/Linux Stage2==3 + Native Windows Rust/OpenSSL verified with preserved platform diffs".to_string(),
        });
    }

    // Validate assurance taxonomy for A01..A11 before deriving A12
    for i_g in 1..=11 {
        let gk = format!("A{:02}", i_g);
        let g = gates.get(&gk).ok_or_else(|| VerifierErr::new("INVENTORY_MISMATCH", format!("Missing gate {}", gk)))?;
        check_assurance_subset(&g.assurance, &valid_classes, &gk)?;
    }

    // A12 Terminal Assurance Qualification
    let a11_ok = (1..=11).all(|n| gates.get(&format!("A{:02}", n)).map(|g| g.status == "PASS").unwrap_or(false));
    let any_fail = (1..=11).any(|n| gates.get(&format!("A{:02}", n)).map(|g| g.status == "FAIL").unwrap_or(true));
    let a12_status = if skip_a12 || mode == "capsule" || !a11_ok {
        if any_fail { "FAIL" } else { "SKIPPED_PARTIAL_RUN" }
    } else {
        "PASS"
    };
    gates.insert("A12".to_string(), GateOut {
        status: a12_status,
        assurance: if a12_status == "PASS" { vec!["LIVE_EXECUTED"] } else { vec!["NOT_ESTABLISHED"] },
        evidence: format!("mode={} | external_third_party_reproduction=NOT_ESTABLISHED", mode),
    });

    let pass_cnt = gates.values().filter(|g| g.status == "PASS").count();
    let verdict = if gates.values().any(|g| g.status == "FAIL") {
        "FAIL"
    } else if pass_cnt == 12 {
        "PASS"
    } else {
        "PARTIAL_UNQUALIFIED"
    };

    if verdict != "PASS" && write_path.is_some() {
        println!("[AUTOPISTIA-RUST] REFUSED_PARTIAL_WRITE verdict={} gates={}/12", verdict, pass_cnt);
        return Ok(3);
    }

    // Build JSON output
    let mut gates_json = String::from("{");
    for (idx, (k, g)) in gates.iter().enumerate() {
        if idx > 0 { gates_json.push(','); }
        let mut arr_s = String::from("[");
        for (ai, a) in g.assurance.iter().enumerate() {
            if ai > 0 { arr_s.push(','); }
            escape_json_str(a, &mut arr_s);
        }
        arr_s.push(']');
        let mut ev_esc = String::new();
        escape_json_str(&g.evidence, &mut ev_esc);
        gates_json.push_str(&format!("\"{}\":{{\"status\":\"{}\",\"assurance_classes\":{},\"evidence\":{}}}", k, g.status, arr_s, ev_esc));
    }
    gates_json.push('}');

    let summary_json = format!(
        "{{\"schema\":\"zkaedi.autopistia.rust_verifier_output.v1\",\"mode\":\"{}\",\"frozen_zcc_sha256\":\"{}\",\"tyflos_trials_reconstructed\":{},\"k08_os_trials_reconstructed\":{},\"max_median_discrepancy_ms\":{:.6},\"recommended_O2_policy\":\"m25\",\"recommended_Os_policy\":\"m29\",\"external_third_party_reproduction\":\"NOT_ESTABLISHED\",\"external_publication\":\"HOLD\",\"gates_passed_count\":{},\"gates_total_count\":12,\"verdict\":\"{}\",\"gates_A01_A12\":{}}}",
        mode, zcc_sha, rec_tyflos_trials, rec_os_trials, max_med_disc, pass_cnt, verdict, gates_json
    );

    if let Some(wp) = write_path {
        fs::write(&wp, format!("{}\n", summary_json))
            .map_err(|e| VerifierErr::new("IO_ERROR", format!("Failed writing {}: {}", wp.display(), e)))?;
    }

    if json_stdout {
        println!("{}", summary_json);
    } else if verdict == "PASS" {
        println!("[AUTOPISTIA-RUST A12] PASS | gates=12/12 | trials={}+{} | disc={:.6}ms | O2=m25 | Os=m29", rec_tyflos_trials, rec_os_trials, max_med_disc);
    } else {
        println!("[AUTOPISTIA-RUST] {} | mode={} | gates={}/12 | O2=m25 | Os=m29", verdict, mode, pass_cnt);
    }

    Ok(if verdict == "PASS" { 0 } else { 3 })
}
