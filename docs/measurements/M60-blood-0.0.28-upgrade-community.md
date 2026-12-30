# M60 — Blood v0.0.28 upgrade + community-inspired source/ingest hardening

**Date:** 2026-12-30  
**Compiler:** Blood v0.0.28 (`blood 0.0.28 (#de7e0ab5, store vintage #b6a0044a)`; release tag commit `c3b7430d145ebedb7248e0b92a86780d14c8c211`)  
**Scope:** catch up from Blood v0.0.26 across v0.0.27 + v0.0.28, refresh the vendored Android host, fix the CLI Bank package ceiling, and adopt community patterns from Blood's ecosystem for source plugins and CBZ ingest.

## Why v0.0.28

- **v0.0.27** (released 2026-12-30T03:19:07Z) is a major release: explicit `tls.Tls`/`crypto.Crypto` capabilities across networking/auth packages, root `Grant.source:` required, `pkg/bsqlite`/`sql.sqlite` `.Random` caps with seeded random, `std.Box` linear values, new `pkg/text/font`, `pkg/parquet` and 8 `pkg/mcp/*` packages, dotfile static-file 404 default, cache 47/wire 33/sig v17/hot v14.
- **v0.0.28** (released 2026-12-30T09:29:24Z) replaces `crypto.openssl`/`tls.openssl` with pinned **AWS-LC + Argon2** (`crypto.awslc`/`tls.awslc`), adds TLS 1.3 server support, smooth wheel scroll, improved word boundaries, and small `ui.Input.Wheel`/`Ephemera`/`ScrollAt` field additions. Redspine's own egress FFI still links its custom OpenSSL wrapper directly, so no Redspine crypto/tls dep swap was needed.
- Community analysis in [research 19](../research/19-blood-ecosystem-2026-12-30.md) highlighted donor ideas now adopted here: mirror fallbacks (`openpanama`), cookie jars (`blood-cookie`), richer CSS selectors (`bsoup` v0.3.3), CBZ/image format hardening (`bloodread`/`bloodfile`), and the `redspine_cli` Bank no-install fix.

## Upgrade changes applied

### Toolchain, locks and manifests

- `.blood-version` `0.0.26` → `0.0.28`; `workspace.blood` `toolchain: "0.0.28"`; local default toolchain installed as v0.0.28 (`~/.blood/toolchains/v0.0.28`).
- `blood pkg update` refreshed root `package.lock` to tag `v0.0.28` / commit `c3b7430d145e`.
- Added `source: .Blood` to root `Grant` entries; added `.Random` to `sql.sqlite`/`bsqlite` caps and transitive grants across `packages/server`, `packages/sync-store`, `spikes/d1-store`, `spikes/integration`, `spikes/s5-web/fallback`.
- Added `std.sys.Random.Live` / `std.sys.Random.Fixed` providers to test `provide` blocks and server/sync main wiring; removed the illegal inner `provide sql.sqlite.Open` in `spikes/d1-store/src/bench.blood`.
- v0.0.27/v0.0.28 migration rules were reviewed (Random seeding, `Sqlite.export_bytes`, TLS/crypto needs, toolchain pin); `blood check` is clean.

### Vendored Android host (v0.0.28 `ui.android` / `pkg/ui`)

- Added upstream `a11y_announce.h`; refreshed `view_jni.inc` (a11y flag on `view_event`, `takeAnnouncements`, snapshot helper), `text_android.h`, `ui_clips.h`, `ui_host_abi.h`, `ui_host_abi_gen.h`.
- Merged upstream `native_activity.c` announcement fields/teardown and the `blood_ui_field_offsets` symbol (returns 0 so `pkg/ui` falls back to bidi measurement), while preserving Redspine's custom NativeActivity a11y bridge, fling/pinch/double-tap gesture state, external texture slots, serif face slot, reduce-motion and WindowHost hooks.

### Community-inspired source and ingest improvements

- **Mirror fallback for declarative sources** (`openpanama` pattern): `JsonEndpointSpec` and `HtmlEndpointSpec` accept optional `fallback_urls` (max 8). Validation renders placeholders and enforces the same allowlist/SSRF rules on every mirror. `render_url_candidates` renders primary + mirrors with `{query}/{id}/{chapter_id}/{genre}/{status}/{order}/{page}/{offset}`, and source fetches try mirrors in order, reporting aggregated `all source mirrors failed: primary: …; fallback #N: …` details. Wired through search, HTML/JSON feeds, chapters, pages, chapter sync, AJAX chapter fetch, and cover backfill.
- **Persistent per-source cookie jar** (`blood-cookie` pattern): `source_cookies.blood` stores scoped cookies per source in `app_setting` (`source_cookie:<source_id>`), parses `Set-Cookie` attributes (domain/host-only, path, `Max-Age`, `Secure`, `HttpOnly`), filters by host/path/expiry, sends `Cookie` on all source fetches, captures cookies from every redirect/response, and clears them when a source is deleted.
- **Richer HTML selectors** (`bsoup` v0.3.3 pattern): `sources_html.blood` now supports sibling combinators `+`/`~` and structural pseudo-classes `:first-child`, `:last-child`, `:only-child`, `:nth-child(...)`, `:not(...)` with validation and unit coverage.
- **CBZ/image hardening**: ComicInfo `Publisher` is parsed and carried into the upload manifest publisher; `sniff_image_dimensions` now recognizes BMP headers (including top-down negative heights) and `.bmp` pages map to `image/bmp`.
- **Blood Bank CLI ceiling**: `packages/cli/package.blood` now declares explicit matching `caps`/`test_caps` so `redspine_cli` grants no longer exceed its own ceiling.

## Files

- Root/upgrade: `.blood-version`, `package.lock`, `workspace.blood`; `packages/{server,sync-store}/package.blood`, `packages/cli/package.blood`; `spikes/{d1-store,integration,s5-web/fallback}/package.blood`, spike tests/main/bench.
- Android host: `packages/android/host/pkg/ui/android/host/{native_activity.c,a11y_announce.h,view_jni.inc,text_android.h}`, `packages/android/host/pkg/ui/{ui_clips.h,ui_host_abi.h,ui_host_abi_gen.h}`.
- Server: `packages/server/src/{sources.blood,sources_html.blood,api.blood,source_cookies.blood,cbz.blood,uploads.blood}`; tests `{sources_tests,sources_html_tests,source_cookie_tests,cbz_tests}.blood`.
- Web wasm rebuilt: `packages/web/web/surface.wasm`.

## Verification (2026-12-30, Blood v0.0.28)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Server tests | **77/77** (API **22/22**, sources **19/19**, sources_html **19/19**, source_cookie **3/3**, CBZ **4/4**) |
| Client model tests | **150/150** |
| Sync-store tests | **11/11** |
| Egress tests / live TLS | **4/4** / **21/21** |
| Metadata tests | **8/8** |
| Server live contract / sync / ingest / acquisition | **78 / 86 / 120 / 33** passed |
| Backup restore/GC / Calibre import | **26 checks** / **3 works** |
| Offline gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh` | **PASS=20 FAIL=0** (web real smoke OK) |
| Full gate with Android `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` | **PASS=22 FAIL=0** |
| Android core tests | **56/56** |
| Android arm64 cdylib + APK build | **ok** — **0.2.163** / versionCode **1163**, SHA-256 `7c294c359855e8e90b1673bf4c11ea6613371e03640cb2c8ba92a105057b9b9d` |
| Phase 4 emulator runtime QA | **136/136** checks on **0.2.163** build (M60 rerun, crash log empty) |

## Known limits / follow-ups

- Source cookies currently parse `Max-Age` (no `Expires` HTTP-date parser yet); they are per-source and cleared on delete, but there is no UI to inspect/clear them separately yet.
- Fallback mirror fetching is covered by rendering/validation tests; live multi-host network failover was not exercised offline.
- Donor spikes under `spikes/s4-android` and `spikes/s5-web/fallback` keep their standalone historical `package.lock` files.
- External Blood Bank re-index is required to confirm `redspine_cli` now installs; `redspine_android`'s external `Pdfium` `.Unsafe` check remains a documented Bank limitation.
- Further community ideas from research 19 not adopted yet: RSS/Atom/JSON Feed source discovery (`web-feeds`), source cookie UI, richer source diagnostics, `bloodfile`-style archive helpers.
