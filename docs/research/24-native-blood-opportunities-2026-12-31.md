# 24 — Native Blood & performance opportunity survey (2026-12-31)

**Date:** 2026-12-31  
**Scope:** where Redspine still carries native C, Java, JavaScript or Python logic that can move to pure/native Blood or shrink FFI boundaries, and which pieces should be replaced, kept or migrated behind an ADR. No production code was changed in this pass.  
**Baseline:** Redspine working tree at commit `a576c4f` (Blood **0.0.28**, migration 24).  
**Tags:** `[V]` locally verified in the Redspine tree or Blood 0.0.28 toolchain, `[C]` upstream/docs claim not executed, `[I]` recommendation.

## 1. Bottom line

- The remaining non-Blood surface is concentrated in four places: `packages/android/android_platform_shim.c` (3,745 lines) + Java (`RedspineActivity.java` 2,395, `OfflineDownloadJobService.java` 512, `RefreshJobService.java` 394), `packages/web/web/host.js` (2,680 lines), server crypto/sandbox FFI (`sandbox_shim.c` 215 lines + libsodium) and TLS FFI (`tls_shim.c` 529 lines + OpenSSL), plus operational Python (`scripts/backup.py` 375 lines).
- The highest-leverage, lowest-risk wins are not algorithm ports — they are **deleting duplicated orchestration logic**:
  1. Android JobServices reimplement HTTP, JSON, hex, URL encoding, manifest I/O and token decryption in Java while Blood already has the same logic in `abi_net.blood` / `abi_reader.blood` / `packages/client`.
  2. Android ImgQ's ~1,000-line priority queue / disk cache / LRU / desired-set policy in C can live in Blood; only `BitmapFactory`/`BitmapRegionDecoder` JNI calls need C.
  3. `scripts/backup.py` is the **only** documented Python runtime requirement for releases; the format/checksum logic already exists in `packages/store/src/backup.blood` and `packages/server/src/backup.blood`.
  4. Client JSON parsing still uses ~58 hand-written `std.json.Value.parse`/field extraction sites across model files while server code uses 230 `@derive(std.Json)` declarations.
  5. Android PDFium shim exposes TOC/page-text/serialization beyond rasterization even though pure Blood `pdf` already parses TOC/text/page trees on the server.
- Higher-risk strategic items (server crypto/TLS FFI removal) are explicitly **security/ADR gated**: `docs/decisions.md` requires audited primitives until Blood crypto/TLS is audited, and Blood 0.0.28 `std.crypto` has no XChaCha20-Poly1305 / secretbox equivalent for the existing tracker envelope.

## 2. Current non-Blood surface `[V]`

| Area | Native/other code | What it does today |
|---|---|---|
| Android platform shim | `android_platform_shim.c` 3,745 lines | JNI activity/vm helpers, HTTPS via `HttpURLConnection` + custom CA socket factory, Keystore encrypt/decrypt, image decode + region decode, platform calls (intents/SAF/share/notifications/insets/fullscreen), update APK download, ImgQ queue/cache/decode (from line ~2762), reader gesture/zoom bridge |
| Android Java | `RedspineActivity.java` 2,395 lines; `RefreshJobService.java` 394; `OfflineDownloadJobService.java` 512 | Activity lifecycle/intents, accessibility tree provider, SAF/input/clipboard/PIN UI glue; background refresh and offline download jobs (HTTP, JSON, hex, CA, manifest, backoff, notifications) |
| Android PDF | `pdfium_shim.c` 988 lines | PDFium open, page count/size, render/render-view, TOC, page text, async render/open/content serialization |
| Web | `host.js` 2,680; `render.js` 1,631; `window.js` 400; `abi.js` 262; `editor.js` 193 | Browser host DOM/accessibility/overlay/polish/semantics, canvas renderer, wasm window props, surface ABI |
| Server FFI | `sandbox_shim.c` 215 lines + libsodium | Landlock confinement syscall wrapper + `redspine_tracker_random/seal/open` (secretbox) |
| Server KDF | `kdf.blood` via libsodium | `crypto_pwhash_str` / `crypto_pwhash_str_verify` Argon2id PHC strings |
| Egress TLS | `tls_shim.c` 529 lines + system libssl/libcrypto | Pinned-sockaddr TLS connect (verified/public/unverified), read/write, peer summary |
| Ops/QA Python | `backup.py` 375; `calibre_import.py` 639; `benchmark.py` 541; tests/smoke scripts | Backup/verify/restore; Calibre import helper; benchmark; QA/smoke harnesses |

## 3. Prioritized opportunities

### Tier 1 — high payoff, low/medium risk

**1. Fold Android JobServices into Blood `[V]` `[I]`**
- `RefreshJobService.java` and `OfflineDownloadJobService.java` duplicate HTTP (`HttpURLConnection`, custom CA), JSON extraction (`rpJsonString/Bool/Long`), hex/URL helpers, manifest read/write, backoff and token decryption.
- Blood already owns HTTP (`abi_net.blood`, `AndroidHttps`), offline manifests (`packages/client/src/model_offline.blood`), URL/JSON utilities, and Keystore access.
- Plan: keep Java as a thin JobService/scheduling/notification shell; expose Blood job entry points (e.g. refresh and offline-download drivers) that use existing Blood HTTP/state logic and return a compact result/plan to Java. Delete Java JSON/HTTP/manifest/hex/URL helpers.
- Payoff: ~500–700 lines of duplicate Java removed; background behavior matches foreground Blood flows.
- Risk: Android JobService lifecycle/foreground notification and process-death resume still require Java; cover with emulator/JobScheduler tests.

**2. Move Android ImgQ queue/cache policy into Blood `[V]` `[I]`**
- `android_platform_shim.c` lines ~2762–3744 implement `RP_IMGQ_CAP` priority queue, desired-key set/ranking, 4 worker threads, disk cache and strip-cache bookkeeping, result slots/RGBA copy.
- Only `BitmapFactory` (full decode) and `BitmapRegionDecoder` (tiled regions) genuinely need JNI/native Android APIs.
- Plan: Blood owns queue state, priority/desired filtering, disk-cache policy and tiling decisions; C shim exposes narrow decode/region calls and (if kept) pthread worker bridge. Alternatively route fetch through existing `abi_net` Blood HTTPS queue.
- Payoff: ~1,000 lines of C/state machine reduced; queue/cache behavior unit-testable in Blood VM tests.
- Risk: bitmap memory/lifecycle timing; preserve RAM-first strip cache and immediate recycle semantics.

**3. Replace `scripts/backup.py` with a Blood CLI `[V]` `[I]`**
- README states Python 3 is required only for the backup helper; `backup.py` implements `backup`/`verify`/`restore`, manifest `redspine-backup-v1`, SHA-256, SQLite online backup, blob copy/GC-aware rules.
- `packages/store/src/backup.blood` and `packages/server/src/backup.blood` already own manifest schema, logical checksums, verification and GC logic; `packages/cli` is the natural home.
- Plan: add native backup/verify/restore subcommands (same format), keep tests equivalent (`scripts/backup_test.py` checks can be ported to Blood tests plus packaging smoke), drop Python from release requirements/docs if fully covered.
- Payoff: removes the only runtime Python dependency for releases; single implementation of backup format.

**4. Move Android PDF TOC/page-text/content extraction to pure Blood `pdf` `[V]` `[I]`**
- `android/pdfium_shim.c` exposes `toc`, `page_text`, and async content jobs besides rasterization; `packages/server` already depends on pure Blood `pdf` (`collect_pages`, `extract_all_text`, page trees) and `packages/pdf-probe` already layers pure `pdf` + PDFium raster backend.
- Plan: make `redspine_android` depend on `pdf` for TOC/text/metadata; retain PDFium FFI only for open/size/render/render_view/async render and close.
- Payoff: trims PDFium shim and async content serialization; PDF text behavior matches server.
- Risk: PDFium and Blood `pdf` may differ on malformed/complex PDFs; add fixture parity tests before deleting the PDFium text path.

**5. Typed JSON decoders for client responses `[V]` `[I]`**
- ~50 `std.json.Value.parse` calls in `packages/client/src/model_parsers.blood` plus 8 across other model files; server has 230 `@derive(std.Json)` sites.
- Plan: introduce typed response structs in `packages/protocol`/model and `@derive(std.Json)` decode helpers, keeping tolerant defaults where the server may add/omit fields.
- Payoff: smaller, faster parsing and schema consistency; fewer silent field-name typos.

### Tier 2 — medium payoff or more design work

**6. Shrink `packages/web/web/host.js` `[V]` `[I]`**
- Upstream `pkg/ui` v0.0.28 `host.js` is 1,272 lines vs Redspine's 2,680; the extra ~1,400 lines are Redspine-specific `initPagePolish`, cover/overlay state, `frameDigest` and `semantics` accessibility/label logic. `render.js` (1,631 vs upstream 1,539) is already close and should stay synced rather than forked further.
- Plan: compute semantic/a11y/overlay/cover plans and frame diffs in Blood wasm (`redspine_web` already exports `api_screen()` and window props); keep JS as a generic DOM mutation/accessibility-apply loop, aligned with `pkg/ui`.
- Payoff: less browser JS, testable semantics in Blood, easier upstream renderer updates.

**7. Shrink `RedspineActivity.java` where state is not an Android callback `[V]` `[I]`**
- Keep true platform callbacks (lifecycle/intents, `AccessibilityNodeProvider`, SAF, input, clipboard, PIN UI). Audit intent/deep-link parsing, playback/zoom state, and view-tree sync decisions to move into `redspine_android_core`/`abi.blood`.
- Lower priority until JobService/ImgQ consolidation lands; needs emulator QA coverage.

**8. Native Calibre/benchmark/QA CLI only if distribution needs it `[C]` `[I]`**
- `scripts/calibre_import.py` (639) overlaps the Blood Calibre importer; `scripts/benchmark.py` (541) and QA scripts are developer tools and can stay Python unless native single-binary tooling is a goal.

### Tier 3 — strategic, security/ADR or platform gated

**9. Consolidate server libsodium FFI `[V]` `[C]` `[I]`**
- `kdf.blood` calls `crypto_pwhash_str`/`_verify`. `std.crypto.argon2id` is pure Blood and can generate/verify Argon2id outputs, but the PHC parameter string format and tuned ops/mem limits must be preserved so existing `$argon2id$...` hashes still verify.
- `tracker.blood` uses libsodium secretbox (XSalsa20-Poly1305, 24-byte nonce) through `sandbox_shim.c`. Blood 0.0.28 `std.crypto` provides ChaCha20-Poly1305/AES-GCM (12-byte nonce), not XChaCha/secretbox. Removing libsodium needs a versioned envelope migration (new AEAD for new tokens, legacy decrypt/rewrap path).
- `sandbox_shim.c` Landlock wrapper can remain a tiny syscall shim unless Blood exposes a direct Linux Landlock/syscall path.
- **Constraint:** `docs/decisions.md` ADR and `docs/gap-register.md` G-KDF require a new ADR after audit before production Blood crypto replaces audited native primitives.

**10. Replace OpenSSL egress FFI with `tls.awslc`/`crypto.awslc` `[C]` `[I]`**
- `packages/egress_tls/src/tls_shim.c` (529 lines) wraps OpenSSL; `redspine_egress` already owns pure URL/SSRF/allowlist policy.
- `tls.awslc` is statically linked AWS-LC and would drop system `libssl`/`libcrypto` runtime deps, but must preserve IP-pinned sockaddr dialing, hostname check, SNI, custom CA files, unverified/public modes and Android ABI build support. Confirm AWS-LC availability for Android target before committing. Already listed in note 21.

## 4. Suggested order

1. `scripts/backup.py` → Blood CLI (small, removes documented Python runtime requirement).
2. Client typed JSON decoders (contained, test-friendly).
3. Android JobServices → Blood driver entry points (largest duplicate deletion).
4. Android ImgQ policy → Blood + PDF TOC/text → pure `pdf`.
5. Web `host.js` semantics/overlays → Blood wasm.
6. `RedspineActivity.java` state audit.
7. Crypto/TLS consolidation after ADR/audit and Android toolchain confirmation.

## 5. Follow-up checklist

- [x] **N1** — **done in M64:** native `redspine-backup` backup/verify/restore/gc CLI in `packages/cli/src/backup.blood`; 33 cross-compat live checks; release bundle/Docker/docs updated (legacy `scripts/backup.py` kept for fallback).
- [~] **N2 (partial, M64)** — `model_wire.blood` typed decoders + single-pass catalog page/source feed, work detail/chapters/reading converted; remaining manual handlers (auth/devices/options/metadata/acquisition/tracker/updates/offline) still use tolerant dynamic fallbacks; client **161/161**.
- [x] **N3** — **done in M64:** `abi_jobs.blood` + `JNI_OnLoad`/`RedspineJobBridge.java`; RefreshJobService 394→167, OfflineDownloadJobService 512→91; shared `model_jobs.blood`/`model_offline.blood`; APK 0.2.215 built/cold-start JNI smoke passed.
- [ ] **N4** — move ImgQ queue/cache/desired-set logic into Blood; keep narrow decode/region JNI; preserve cache/tiling tests.
- [ ] **N5** — move Android PDF TOC/page-text/content to pure `pdf` with fixture parity tests; leave rasterization in PDFium shim.
- [~] **N6 (partial, M65)** — Web `host.js` restored to upstream Blood 0.0.29 (1,412 upstream + six-line `__redspineHost` attach/frame/detach seam; 2,680→1,417) and Redspine browser seams moved to `web/bridge.js`; `window.js`/`editor.js` rebased on 0.0.29. Remaining: align `render.js` WebGPU/text behavior with upstream and move more bridge policy into Blood ([M65](../measurements/M65-upstream-web-host.md)).
- [ ] **N7** — audit `RedspineActivity.java` for pure-state migration.
- [ ] **N8** — ADR + audit decision for `std.crypto` Argon2/AEAD and `tls.awslc`; do not remove libsodium/OpenSSL before that.
