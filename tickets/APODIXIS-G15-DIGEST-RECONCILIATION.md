# ZKAEDI APODIXIS — G15 Dual-Format Git Object Digest Reconciliation

- **Status:** Supplemental erratum (Commits A–F preserved byte-for-byte without rewrite)
- **Root Cause Explanation:** Earlier transcripts hashed raw uncompressed commit payloads (`git cat-file commit <oid> | sha256sum`), whereas `APOTELEIOMA_OMEGA_EVIDENCE_SEAL.json` hashed the Git-framed object representation (`"commit " + str(len(raw)) + "\0" + raw`). Both digest streams identify the exact same immutable Git objects on disk.

| Commit | Git OID | Tree OID | `sha256_body_only` (`git cat-file commit`) | `sha256_with_git_hdr` (`"commit <len>\0" + raw`) |
|---|---|---|---|---|
| **A** | `357e36021d3e66c013330958054dad41ce949ea6` | `9417bfede4c5752b61cf00908127b307302f7a61` | `ddb45c3617ae69bf3fda00e9e90a16de999eeb2062bb5c2d45b87d64994bcad4` | `c76629f0627a8e4f31508a4d3e3bfd8080775dd2e554cf8bb599b2b5a164acc9` |
| **B** | `90973b911f08e879edae221f7b55b79abca99b7f` | `eccc038eae3a7a7ea0a157bc16499a12b92eed53` | `03d524d5eef1de1637afccd668b88ef75b4c065cb6007ae8bc1afd731d0ffd17` | `4e55bbbb561a483a57d0063e473e42a2c66cc586055ae08db5ba0f36c55757da` |
| **C** | `1e156c27418e005c937fa68c7f6bbf0795594305` | `da887394b1da33933651b61962e12a78fb20db74` | `e60e65b23cdef5d3f2f7b96913f6367d41a570013af712264c6f76a64d5c12fa` | `8b17462db5f669a9d4d411fdb5777feb58c6a54b87e216a2d5125d95f310a8e8` |
| **D** | `bb28fbd63a0771140b68ef32173182f125a88815` | `b25c1ace5943b1f9850c0a5fa18ea03acba63ff7` | `af579b844a27992c7afd073115414db1bf00f419632813a1b0836ecd20f02c47` | `2c6610a85a6f9c66ee83a9a0f71648380ef19e7fb0d2d7b323545ee1ac2a81a4` |
| **E** | `d5449ef229ab167a699436b98ffc50ded35e43ae` | `9aa85f6a26c47f2ffa6476d4f06cf7fd395423f9` | `ecb7777c0fe766af0b9d986f618704da9f4a952153e9c71eddeef017666fc9ef` | `a6d72a2405cd933c10d81a567fc1abda3cbe08fed73bfdc4094c452bc573b10c` |
| **F** | `0ffe3fd9dc4e19c76d0a499beb6998fba775f1bd` | `ba9f5a473cbca09091d6529d2cb2812bdc394e0a` | `50419b44c268ab279d6b33ae3eb3445ed710945b64d6464acd24560e45b4582e` | `b6af449ce3d3360495db617438a5193fab678358cd8156db1fd527d026801a4a` |

- Verification harness: `tests/test_git_digest_reconciliation.py` (receipt: `APODIXIS_G15_DIGEST_RECEIPT.json`).
- `NC01_WRONG_GIT_DIGEST_FORMAT`: rejected with `DIGEST_FORMAT_MISMATCH`.
