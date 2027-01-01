# 26 — Community Blood package adoption decisions (2027-01-01)

**Date:** 2027-01-01  
**Scope:** Decisions from the v0.0.29 upgrade and GitHub package survey ([note 24](24-native-blood-opportunities-2026-12-31.md), [note 25](25-blood-native-libraries-2027-01-01.md)): which community Blood packages were adopted, evaluated/deferred, or rejected, and how Redspine's code was simplified around them. Implementation evidence: [M64](../measurements/M64-blood-adoption-backup-jobs-json.md).  
**Baseline:** Blood v0.0.29 pinned; all package tags locked in `package.lock`.

## 1. Adopted packages (pinned tags, pure Blood)

| Package | Version / tag | License | Use in Redspine | Verification |
|---|---|---|---|---|
| `gamenerds/blood-webp` (`webp`) | v0.1.1 | BSD-3-Clause | Server cover `thumb`/`large` variants are WebP (`blobs/cover_variants/{variant}/<sha>.webp`), `image/webp`, ETag suffix `-webp`; GC prunes both legacy .jpg and .webp orphans | Server **92/92**; RIFF/WEBP magic + `image.Format.Webp` assertions; live contract/ingest pass |
| `Xxcreepz/blood-exif` (`exif`) | v0.1.0 | MIT | Upright JPEG cover variants before fit (orientation only applied when >1) | EXIF orientation 6 test turns 80×40 JPEG into 40×80 WebP thumb |
| `Blood-Libs/whatwg-url` (`whatwg_url`) | v0.2.0 | MIT | `packages/egress` HTTPS URL parsing and redirect resolution; canonicalizes numeric/shorthand IPv4 before SSRF blocklist | Egress **8/8** incl. 2130706433/127.1 → 127.0.0.1 blocked; live source/TLS suites pass |

## 2. Evaluated and deferred

- **`DuoSRX/heme` v0.7.2** (MIT): pure-Blood streaming image engine with 15 codecs (JPEG/PNG/WebP/AVIF/JXL/HEIC/GIF/SVG/TIFF/PSD), linear-light resize, SmartCrop, auto-orient. Verified compiling/building on Blood 0.0.29 in a minimal workspace (probe: PNG/JPEG/WebP/AVIF encode/decode + resize). Deferred for now: ~50,990 non-test lines (~3.3 MB source) and `.Fs/.Scheduler` caps; the lighter `webp` + `exif` packages already deliver WebP variants/EXIF orientation. Revisit if AVIF pages/covers or streaming linear resize become requirements.
- **`0xLulzSec/blood-security` v0.4.0** (MIT): pure-Blood Argon2id with PHC format; verified interoperable both ways with existing libsodium `$argon2id$...` hashes (including `m=65536,t=2,p=1`), plus `verify_login` dummy KDF and fuzz tests. Deferred: unaudited crypto and `caps: []` manifest blocks `.Git` fetch under 0.0.29 (needs workspace/vendored member and a new ADR before replacing audited libsodium).
- **`tunnckoCoreHQ/noble-blood` v0.4.0** (Apache-2.0): clean pure-Blood/AWS-LC XChaCha20-Poly1305 (24-byte nonce) and AEAD/hashes. Deferred: libsodium secretbox is XSalsa20-Poly1305, so existing `tracker_account` rows require a versioned envelope migration/rewrap, and crypto remains unaudited/ADR-gated.
- **`0xLulzSec/bloodstack-dbtools` v0.1.0** (MIT): SQLite snapshot/branch/backup/restore with manifest/SHA-256 and migration ledger. Rejected as backup replacement: DB-file only, no blobs, different manifest/restore semantics, file-copy consistency; Redspine implemented its own native `redspine-backup` CLI preserving `redspine-backup-v1` + blobs + epoch rotation.
- **`Blood-Libs/uri-template`, `unicode-text`, `textwrap`**: verified pure/0.0.29-compatible, but RFC 6570 template semantics don't match Mihon-style source placeholders, and terminal display-width wrapping isn't proportional EPUB word layout; deferred as not drop-in.

## 3. Own-Code Rewrites (Blood-first, shared parity)

- **Native backup CLI**: `packages/cli/src/backup.blood` replaces the Python runtime backup helper (passing 33 cross-compat live checks); legacy `scripts/backup.py` kept for format fallback, with a documented 128 MiB bsqlite snapshot bound.
- **Typed client JSON**: `packages/client/src/model_wire.blood` + single-pass catalog page and source feed decode + typed work/reading/chapter responses; dynamic fallbacks kept for tolerant/malformed inputs; 161/161 client tests.
- **Android jobs into Blood**: `abi_jobs.blood` + JNI_OnLoad bridge; Java JobServices reduced from 906 to 258 lines combined; shared `model_jobs.blood`/`model_offline.blood` helpers unify background/foreground manifest and notification behavior; APK 0.2.215 built, cold-start JNI smoke passed.

## 4. Lessons / constraints recorded for future adoption

- Under 0.0.29, a fetched `.Git` package with a non-empty `needs` row must declare matching `caps` in its manifest; packages advertising `caps: []` while using `std.sys.Random/Fs` cannot be fetched directly (use workspace/path member or patch).
- Test batches in the root workspace must use `marks: [.Test, .Leaf]` so production builds do not compile test-only imports.
- Community package adoption should stay pinned by tag in `package.lock` and covered by differential tests against existing behavior/fixtures before replacing first-party code.
