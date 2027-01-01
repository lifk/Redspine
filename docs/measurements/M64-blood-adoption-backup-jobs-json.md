# M64 — Community package adoption, native backup CLI, typed client JSON and Android jobs in Blood

**Date:** 2027-01-01  
**Compiler:** Blood v0.0.29 (`blood 0.0.29 (#60aab0c7, store vintage #0a10e4f8)`)  
**Scope:** Move duplicated JS/Java/Python/native-handler logic into shared Blood and supported community pure-Blood packages; improve responsiveness (single-pass JSON decoding, WebP cover variants, canonical URL parsing) and Web/Android parity (shared offline/job logic).

## 1. Community Blood packages adopted

- **`gamenerds/blood-webp` v0.1.1** (`webp`, path `webp`, tag `v0.1.1`, BSD-3-Clause): pure-Blood WebP encoder used by `packages/server/src/covers.blood` for thumb/large cover variants. Cover variants are now `<sha>.webp` under `blobs/cover_variants/{variant}/`, served as `image/webp` with ETag suffix `-webp`; GC removes orphan `.jpg` and `.webp` variants. Server tests assert RIFF/WEBP magic and `image.Format.Webp`; 92/92 server tests pass.
- **`Xxcreepz/blood-exif` v0.1.0** (`exif`, tag `v0.1.0`, MIT): pure-Blood JPEG EXIF orientation detection + pixel rotation; cover resize variants now orient decoded JPEG pixels before fitting (`exif.orientation` + `exif.upright` only when orientation > 1; no extra copy for upright images). New api test embeds EXIF orientation 6 in a JPEG and verifies an 80×40 source produces 40×80 WebP thumb.
- **`Blood-Libs/whatwg-url` v0.2.0** (`whatwg_url`, tag `v0.2.0`, MIT): pure-Blood WHATWG URL parser/joiner used by `packages/egress/src/policy.blood`; replaces the hand-rolled HTTPS authority splitter and redirect resolver (~170 lines removed). Hosts are canonicalized through WHATWG parsing before SSRF checks (so numeric/shorthand IPv4 like `https://2130706433/` and `https://127.1/` resolve to `127.0.0.1` and are blocked); userinfo, control characters, non-https, and port 0 remain rejected. 8/8 egress tests pass including new canonicalization assertions; all live source/metadata/TLS suites pass.

Evaluated but not adopted in this pass (see [research 26](../research/26-blood-adoption-decisions-2027-01-01.md)): `DuoSRX/heme` v0.7.2 (compiles/builds on 0.0.29 and is a strong cover/AVIF/streaming engine, but 50,990 non-test lines / ~3.3 MB source); `0xLulzSec/blood-security` v0.4.0 (Argon2id PHC verified compatible with existing libsodium hashes, but unaudited and its `caps: []` manifest blocks `.Git` fetch under 0.0.29); `tunnckoCoreHQ/noble-blood` v0.4.0 (XChaCha20-Poly1305 available, but existing XSalsa20 secretbox rows need envelope migration and crypto ADR); `0xLulzSec/bloodstack-dbtools` v0.1.0 (DB-file-only snapshots; not a fit for Redspine blobs/manifest v1).

## 2. Native Blood backup CLI (Python runtime removed for backup)

- New `packages/cli/src/backup.blood` (namespace `redspine_cli.backup`, ~1.4k lines) implements `backup`, `verify`, `restore`, `gc`, global `--db-name`/`--blobs-name`, `--force`, `--dry-run`, and help with exact `redspine-backup-v1` manifest/field/UTC timestamp compatibility and streaming SHA-256.
- Uses direct `bsqlite` Database API (`packages/cli/package.blood` direct `bsqlite` dependency; workspace root `Grant` for `via sql.sqlite → bsqlite` removed as no longer needed) for online snapshot, integrity/schema checks, asset-reference checks, log-epoch UUID rotation, GC queries, and staged atomic restore with rollback/WAL cleanup.
- `scripts/backup.py` remains as a compatible legacy Python tool; `scripts/backup_test.py` accepts `--backup-bin` / `REDSPINE_BACKUP_BIN` and verifies legacy→native and native→legacy backup/verify/restore plus tamper rejection (**33 checks**).
- Release bundle (`scripts/make-release.sh`) now builds/bundles `redspine-backup` + `scripts/redspine-backup` launcher and drops `backup.py`; Dockerfile builds/copies native binary; server `/api/v1/backup/status` commands, README, OPERATIONS, SECURITY and docs updated. Python remains only for optional Calibre helper / dev tests / Docker healthcheck.
- **Known limit:** native snapshots use `bsqlite.Database.export_bytes`, bounded at 128 MiB database image; larger databases should continue using legacy `scripts/backup.py` until bsqlite exposes streaming backup. Tests cover normal sizes and all format semantics.

## 3. Typed/shared client JSON decoding (single-pass, faster, less code)

- New `packages/client/src/model_wire.blood` (~1,127 lines): `@derive(std.Json)` wire DTOs + conversion functions for catalog pages/works/facets/collections, work detail (editions/copies/assets), chapters/reading/overview, source plugins/filters/search/chapters/pages, and raw range union support.
- `packages/client/src/model_responses.blood`: `on_works` / `on_all_works` decode a catalog page once (works + facets + next_cursor) instead of 3 full parses; typed `ChapterProgressWire` preserves old-values-on-malformed behavior.
- `packages/client/src/model_workbench.blood`: source feed search + page decoded in one `parse_source_feed` pass instead of double parse.
- Existing dynamic `std.json.Value` parsers remain as tolerant fallbacks for malformed/mixed-list legacy inputs and test-facing helpers; `model_parsers.blood` stays under the 4,000-line production budget (3,766 lines).
- Client tests **161/161** (4 new typed/single-pass/fallback tests); server/workbench tests pass.

## 4. Android background JobServices → Blood (parity + 3× smaller Java)

- New `packages/android/abi_jobs.blood` (~546 lines) exports `blood_android_job_refresh`, `blood_android_job_offline`, `blood_android_job_offline_has_queued` and `JNI_OnLoad`; new `RedspineJobBridge.java` (27 lines), `JNI_OnLoad`/RegisterNatives + foreground flag/result buffer bridge in `android_platform_shim.c` (~199 lines added); Android package symbols updated.
- `RefreshJobService.java` **394 → 167 lines**; `OfflineDownloadJobService.java` **512 → 91 lines**; remaining Java is JobService lifecycle/prefs/ConnectivityManager/Calendar/notification shell/JobScheduler only. All HTTP, JSON, URL encoding, token decrypt, manifest read/write, atomic page writes, slugging, backoff/state logic moved to Blood.
- New `packages/client/src/model_jobs.blood` (~311 lines) + tests (`model_jobs_tests.blood` **12/12**) hold shared job settings/interval/override/clamp/quiet-hours/gating/notification/updates parsing; `packages/client/src/model_offline.blood` gains shared manifest list JSON, pending check, page source/asset path helper and single manifest-page decoder used by both foreground reader and background jobs.
- APK rebuilt: **0.2.215**, versionCode 1215, SHA-256 `d053953d4dce6f69d3c338a1c66f7326822963e6a89312ec8539b08c2fd3553c`; ELF exports include `JNI_OnLoad`, `blood_android_job_*`. Agent emulator smoke confirmed cold-start JobService `Registered RedspineJobBridge natives` and Activity launch without crash; full Phase 4 emulator QA not rerun in this pass.
- Behavior notes: background manifest rewrite now matches foreground schema/slug behavior (unknown fields dropped, `downloading` normalized to `queued`, UTF-8 byte slug); error strings from HTTP may differ slightly from Java `HttpURLConnection` messages; job prefs keys `redspine_bg_refresh`/`last_refresh_ms`/`last_unread`/`last_error`, job ids 4204/4206 and notification tags preserved.

## 5. Verification (2027-01-01, Blood v0.0.29)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Architecture check | **ok** (pure=5 batches=9 size_budget=4000) |
| `blood lint --format=compact` | exit 0 (baseline advice only) |
| Client `model_tests.blood` / `model_jobs_tests.blood` | **161/161** / **12/12** |
| Server tests | **92/92** (incl. WebP/EXIF cover + backup status updates) |
| Sync-store / protocol / epub / egress / egress_tls / metadata | **15/15**, **3/3**, **2/2**, **8/8**, **1/1**, **8/8** |
| CLI tests | **2/2** |
| Android core tests | **57/57** |
| Full offline + Android gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` | **PASS=24 FAIL=0** (root_check, sync_store, server, egress, egress_tls/metadata checks/builds, build_backup_cli, live contract 78/78, sync 86/86, ingest 120/120, acquire 33/33, TLS 21/21, backup 33, Calibre 3, web real smoke OK, Android APK build, agent docs) |
| Web wasm rebuild | **ok** — `surface.wasm` 4,634,675 bytes (typed decoders + job/offline helpers) |
| Android APK | **0.2.215** / versionCode 1215, SHA-256 `d053953d4dce6f69d3c338a1c66f7326822963e6a89312ec8539b08c2fd3553c` |

## 6. Remaining follow-ups

- Evaluate Heme or WebP/AVIF for further image pipeline gains (streaming/linear resize/AVIF), keeping the 3.3 MB source/compile tradeoff in mind.
- Consider migrating tracker/KDF crypto under a fresh ADR (pure-Blood Argon2id / XChaCha20-Poly1305 verified interoperable in research 25/26) without dropping audited libsodium until review.
- Complete typed decoders for remaining manual client handlers (auth/devices/options/metadata/acquisition/tracker/history-updates, CBZ manifest/offline) and move more job manifest JSON to typed structs.
- Larger databases >128 MiB need a streaming bsqlite backup export (or legacy Python fallback documented).
- Full Phase 4 emulator runtime QA + background refresh/download emulator flows should be rerun against the 0.2.215 APK.
