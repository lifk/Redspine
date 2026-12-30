# Blood agent reference

Last updated: **2026-12-30** (Blood v0.0.28 upgrade applied in M60; daily ecosystem check).  
Source of truth: official [`anomalyco/blood`](https://github.com/anomalyco/blood) docs and skill, checked against Redspine's [`.blood-version`](../../.blood-version).

## Current state

- Redspine pins **Blood 0.0.28** in `.blood-version` and `workspace.blood` (`toolchain: "0.0.28"`); local compiler verified as `blood 0.0.28 (#de7e0ab5, store vintage #b6a0044a)`, and the local default toolchain was moved to 0.0.28. Release tag commit `c3b7430d145ebedb7248e0b92a86780d14c8c211` (2026-12-30T09:29:24Z).
- **Upgraded from v0.0.26 to v0.0.28** (2026-12-30, M60, crossing both v0.0.27 and v0.0.28): root `package.lock` refreshed to tag `v0.0.28`; root `Grant` entries gained `source: .Blood`; `.Random` added to `sql.sqlite`/`bsqlite` caps, transitive grants and all test `provide` blocks (`std.sys.Random.Live`/`Fixed`); illegal inner `provide sql.sqlite.Open` removed from `spikes/d1-store/src/bench.blood`; vendored Android host/headers refreshed from v0.0.28 `ui.android`/`pkg/ui` preserving local gesture/a11y/texture/WindowHost hooks (new `a11y_announce.h`, `view_jni.inc` a11y event flag/`takeAnnouncements`, `blood_ui_field_offsets` fallback). Redspine's custom OpenSSL FFI in `packages/egress` remains; no direct `tls`/`crypto` package dep swap was needed. See [M60](../measurements/M60-blood-0.0.28-upgrade-community.md).
- **v0.0.27 changes now in tree:** explicit `tls.Tls`/`crypto.Crypto` needs across http/http.tls/grpc/otel.grpc/pg/sql.pg/redis/ui.terminal/jwt; `http.ClientTls`/`tls.UnauditedStore` removed; root `Grant.source:` required; `pkg/bsqlite`/`sql.sqlite` add `.Random` caps and seeded random(); new `pkg/text/font`, `pkg/parquet`, 8 `pkg/mcp/*` packages, bsqlite `OpenBytes`/`export_bytes`; `std.Box` linear values; service-op defaults; static dot-prefixed files 404 by default (dotfiles policy) and cross-origin redirects strip sensitive headers; `CACHE_FORMAT` 47 / `WIRE_VERSION` 33 / `SIG_HASH_DOMAIN` v17 / `hot_state_abi` v14.
- **v0.0.28 changes now in tree:** `crypto.openssl`/`tls.openssl` removed and replaced by pinned AWS-LC `crypto.awslc`/`tls.awslc` (Argon2, TLS 1.3 server, offline archive downloads on first build; no `rsa_pss_pss_*`); `ui.Input.Wheel` adds `notch`/`page`, `Ephemera`/`ScrollAt` wheel easing fields; smooth discrete mouse-wheel scrolling; Unicode word-boundary punctuation; `otel` default User-Agent; `std.cli.report` non-BrokenPipe write failure exit 1; `--read-only-store` permits pinned `Ffi.archives` downloads.
- **Previous upgrades preserved:** M42 (v0.0.25 → v0.0.26), M41 (v0.0.23 → v0.0.25) and earlier measurement records below.
- Official `blood` skill is installed globally at `~/.config/opencode/skills/blood/`; local copy was refreshed 2026-12-30 from upstream dev and reports `0.0.27-dev-2026-12-30` (syntax snapshot `v0.0.27`), including `references/packages.md`. **Load it before editing `.blood` files**; for exact signatures under the pinned 0.0.28 compiler run `blood guide <topic>` / `blood map --sig` and prefer the compiler if the skill lags. Re-check/refresh skill on each release. Community skill `Alyhnte/blood-agent-skill` (MIT) remains optional.
- **M60 community-inspired server features now in tree:** source endpoint `fallback_urls` mirror fallback (max 8, allowlist-validated, aggregated failure details), persistent per-source Cookie jar in `app_setting` (blood-cookie pattern, captured from Set-Cookie across redirects, cleared on delete), extended HTML selectors (`+`, `~`, `:first-child`, `:last-child`, `:only-child`, `:nth-child()`, `:not()`), ComicInfo Publisher in upload manifests and BMP dimension sniffing, and `redspine_cli` explicit `caps`/`test_caps`.
- **Blood Bank status (last checked 2026-12-30T01:48:33Z, pre-M60):** 1,563 packages on Blood 0.0.26 (1,091 work / 293 fail / 179 no-install); Redspine `redspine_android_core`, `redspine_client`, `redspine_egress`, `redspine_metadata`, `redspine_sync_store`, `redspine_web` **work**; `redspine_cli` was **no-install** due to caps ceiling (fixed in M60, re-index pending); `redspine_android` still **fails** externally on its `Pdfium` provider missing `.Unsafe` capability (known external-check limitation). Bank had not yet re-indexed v0.0.27/0.0.28.

## Repository-specific working notes

- The workspace is flattened to one root workspace (`workspace.blood` + root `package.lock`); the old nested `packages/android/workspace.blood` and Android lockfiles are gone. Run root `blood check`; scope tests with explicit targets where needed.
- Shared Web/Android client lives in `packages/client` (`redspine_client`, package `redspine_client.model` + `redspine_client.ui`). `packages/web` is now only the `ui.web` wasm host wrapper.
- **Web/Android feature parity:** Phases 1–5 are complete and verified (2026-12-27; see [design 09](../design/09-shared-client-parity.md), [M36](../measurements/M36-shared-client-android.md), [M37](../measurements/M37-merged-app-shell.md) and [M38](../measurements/M38-android-bridges-retirement.md)). The shared `redspine_client` shell is the Android app main view with the same skeleton as Web; `Platform` detection adapts Read/Continue reader handoff, WorkDetail Read, Unpair and an Android Options panel. Native media bridges use the tiny Java `RedspineActivity` host (`classes.dex`, no UI); the superseded native Catalog/Reading/Settings UI is retired. Native pairing, EPUB/PDF reader and reading-progress outbox stay Android-native; management screens are online-only.
- Useful commands (toolchain in `$HOME/.blood/bin/blood` on this machine; see `docs/DEVELOPMENT.md` for full gate):

```sh
blood check
cd packages/client && blood test src/model_tests.blood --engine vm
BLOOD_BIN=/path/to/blood bash packages/android/run-tests.sh   # core tests, clang wrapper
bash scripts/verify-m2.sh                                     # full local/CI gate
cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
cd packages/android && ./build-apk.sh                         # signed arm64 APK + artifacts
```

## Language and tooling notes to remember

- Load the `blood` skill for syntax/laws. It is authoritative for closures, ownership and traps; when it disagrees with the pinned compiler, prefer `blood guide` / the installed 0.0.28 toolchain and report the discrepancy.
- **Check existing first-party packages before hand-rolling helpers.** Use `blood pkg search <kw>` then `blood pkg add <name>` (re-run with printed `--caps`/`--allow-ffi` and `Grant`s then `blood pkg lock`); `references/packages.md` is in the skill.
- `let mut` is removed; locals are mutable until borrowed. `str` has `.len` as a field; `Vec<T>` and other containers use `.len()`. Use `.clone()` / explicit `move` / `mut` per Blood ownership rules.
- Closures: pass capturing closures straight to calls; only no-capture, no-`needs`/`fails` functions can be stored/returned as `fn(T) -> R`. No `dyn` trait objects yet.
- UTF-8 slicing `s[a..b]` traps at invalid boundaries (`utf8_boundary`); use `.chars()` / `.is_char_boundary(i)`. JSON field attr `@std.Json(omit_empty)` exists; string interpolation uses dollar-brace syntax (not at-brace).
- `blood --json` emits compact `diagnostics: Vec<str>`; workspace/store refusal shapes include `no_project`, `no_store`, `invalid_lock_name`, etc.
- `--frozen` means locked + offline (v0.0.24+). v0.0.26 added stricter dependency/FFI declaration rules; v0.0.27 added explicit TLS/crypto capabilities, root `Grant.source:`, bsqlite `.Random` seeding, service-op defaults and hot ABI v14; v0.0.28 switched first-party TLS/crypto packages to AWS-LC and smoothed wheel scrolling.
- v0.0.24 ownership/API changes still apply: stricter borrowed-value ownership (`.clone()`), read-only result writes need `.view_of_mut()`, external `@derive` wrappers with `needs` need grants, raw `std.tasks.Tasks` lifecycle ops restricted, `pkg/ui` moved to `pkg/motion`/`pkg/color`/`pkg/gpu`, `http.Pool`/`FetchRequest` removed, `CACHE_FORMAT` 37 (now 47); v0.0.25 fixed the loop-body `view_escapes` false positive (#8147).
- M60 adapter notes: `sql.sqlite.Memory`/`Open` now need `std.sys.Random` (`std.sys.Random.Live` in tests or `Fixed`); concrete layers (`provide sql.sqlite.Open(...)`) must stay at `main`/`test` or be threaded via `needs { sql.Db, sql.sqlite.Sqlite }`, never provided inside a helper; `caps`/`test_caps` must cover dependency grants or Blood Bank marks packages no-install.

## How to use this

1. Load the `blood` skill before editing `.blood` files; read `references/{language,errors,traps}.md` when hitting a new compile/ownership error.
2. For exact signatures under the pinned 0.0.28 compiler run `blood guide <topic>` / `blood map --sig`; do not rely on dev-only guide changes until Redspine upgrades.
3. Re-check this reference on each Blood upgrade and daily ecosystem check; the daily notes record release/ecosystem changes and this file records what agents should do.
