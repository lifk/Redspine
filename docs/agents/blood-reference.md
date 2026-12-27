# Blood agent reference

Last updated: **2026-12-27** (daily ecosystem check + docs review).  
Source of truth: official [`anomalyco/blood`](https://github.com/anomalyco/blood) docs and skill, checked against Redspine's [`.blood-version`](../../.blood-version).

## Current state

- Redspine pins **Blood 0.0.23** in `.blood-version`; local compiler verified as `blood 0.0.23 (#304e45c1)`.
- Latest Blood release: **v0.0.25** (2026-12-27T06:47:00Z, target commit `427981f4d5a53da52eaa1f70b75170bd23c2de46`), a **patch release on v0.0.24** (29 commits; no new breaking changes). It fixes five regressions/bugs found after v0.0.24: loop-body temporary `view_escapes` false positive (#8147), cold-check slowdown (#8148), `test_deps` derive `test_caps` (#8143), ThinLTO cold trap-section globals (#8352), batched query layout/header demands (#8367), plus API-diff baseline fix (#8331).
- **Upgrade is pending and not yet applied.** Jump directly from v0.0.23 to **v0.0.25**: run the v0.0.24 migration rules (135 rules: `blood rewrite --to 0.0.24 --from 0.0.23 --apply`) then bump to 0.0.25; v0.0.24's ownership/API breaking changes and 1,026-commit delta still apply. Read [research 13](../../research/13-blood-ecosystem-2026-12-26.md) before bumping; do not pin post-release `dev` commits.
- Official `blood` skill is installed globally at `~/.config/opencode/skills/blood/`; the local copy was refreshed on 2026-12-27 from upstream `dev` and reports **`0.0.25-dev-2026-12-27`** (SKILL.md text still labels its syntax snapshot `v0.0.23`). It now includes **`references/packages.md`** (generated first-party package catalog). **Load it before editing `.blood` files**; for exact signatures under the pinned 0.0.23 toolchain run `blood guide <topic>` / `blood map --sig`. Re-check/refresh the skill when applying the v0.0.25 upgrade.

## Repository-specific working notes (2026-12-26)

- The workspace is flattened to one root workspace (`workspace.blood` + root `package.lock`); the old nested `packages/android/workspace.blood` and Android lockfiles are gone. Run root `blood check`; scope tests with explicit targets where needed.
- Shared Web/Android client lives in `packages/client` (`redspine_client`, package `redspine_client.model` + `redspine_client.ui`). `packages/web` is now only the `ui.web` wasm host wrapper.
- **Web/Android feature parity:** Phases 1–5 are complete and verified (2026-12-27; see [design 09](../../design/09-shared-client-parity.md), [M36](../../measurements/M36-shared-client-android.md), [M37](../../measurements/M37-merged-app-shell.md) and [M38](../../measurements/M38-android-bridges-retirement.md)). The shared `redspine_client` shell is the Android app main view (Home/Library/Imports/Activity/Devices/Options) with the same skeleton as Web; `Platform` detection (`.Web`/`.AndroidApp`) adapts Read/Continue reader handoff, WorkDetail Read, Unpair and an Android Options panel with reader appearance, app update check and device info. Shared outbox uses the paired bearer token, cover slots/slot lifecycle work, and status exposes `shared_*` fields. Native media bridges use the tiny Java `RedspineActivity` host (`classes.dex`, no UI) for SAF picker uploads/covers, chunked upload progress/Cancel, MediaStore download save and the share chooser; the superseded native Catalog/Reading/Settings UI is retired. Native pairing, EPUB/PDF reader and reading-progress outbox stay Android-native; management screens are online-only.
- Current upstream releases/workflows: [Blood Bank](https://bloodbank.console.so/index.json) re-indexed 2026-12-27T00:32:59Z on **Blood 0.0.24** by **1,219 packages**; Redspine entries `lifk/Redspine`: `redspine_android_core`, `redspine_client`, `redspine_web` work; `redspine_android` fails on its `Pdfium` provider `.Unsafe` capability; `redspine_sync_store` now fails under 0.0.24 with `view_escapes` at `src/persist.blood:520` (`row.op_id` borrowed from `rows`). Check/fix during the v0.0.25 upgrade (see research 15).
- Useful commands (toolchain in `/home/luis/.blood/bin/blood` on this machine; see `docs/DEVELOPMENT.md` for full gate):

```sh
blood check
cd packages/client && blood test src/model_tests.blood --engine vm
BLOOD_BIN=/path/to/blood bash packages/android/run-tests.sh   # core tests, clang wrapper
bash scripts/verify-m2.sh                                     # full local/CI gate
cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
cd packages/android && ./build-apk.sh                         # signed arm64 APK + artifacts
```

## Language and tooling notes to remember

- Load the `blood` skill for syntax/laws. It is authoritative for closures, ownership and traps; when it disagrees with the pinned compiler, prefer `blood guide` / the installed 0.0.23 toolchain and report the discrepancy.
- **Check existing first-party packages before hand-rolling helpers.** The refreshed skill adds `references/packages.md` and says to use `blood pkg add <name>` (re-run with printed `--caps`/`--allow-ffi` and `Grant`s then `blood pkg lock`); upstream dev also adds offline `blood pkg search` and a generated package catalog/router (`skills/blood/references/packages.md`, `blood-dev gen-packages`) — dev-only until our toolchain catches up.
- **Latest skill/trap doc corrections (dev, 2026-12-26/27):** traps notes cover the `test` keyword and `Barrier.wait` cancellation (#8448); negated `is`-or scope and `size_of`/`align_of` paths fixed (#4715); `empty_read`/`change_under_view` marked reserved ownership trap names (#8124); `std.tasks.Task.is_finished` added (#8424); style guide notes nested package names/sync layer/lint rules (#8014). Treat these as reference until checked against the pinned compiler.
- Use `.clone()` / explicit `move` / `mut` according to Blood ownership rules. `str` has `.len` as a field; `Vec<T>` and other containers use `.len()`; generic `mut` and `try` error propagation need explicit types/values.
- Closures: pass capturing closures straight to calls; only no-capture, no-`needs`/`fails` functions can be stored/returned as `fn(T) -> R`. There are no `dyn` trait objects yet.
- UTF-8 slicing `s[a..b]` traps at invalid boundaries (`utf8_boundary`); use `.chars()` / `.is_char_boundary(i)`. JSON field attr `@std.Json(omit_empty)` exists.
- `blood --json` emits compact `diagnostics: Vec<str>`; workspace/store refusal shapes include `no_project`, `no_store`, `invalid_lock_name`, etc.
- `--frozen` means locked + offline (v0.0.24); on 0.0.23 check `blood ... --help` before relying on newer CLI flags.
- v0.0.24 pending changes to watch when upgrading: stricter borrowed-value ownership (`.clone()`), read-only result writes need `.view_of_mut()`, external `@derive` wrappers with `needs` need grants, raw `std.tasks.Tasks` lifecycle ops restricted, `pkg/ui` moves to `pkg/motion`/`pkg/color`/`pkg/gpu`, `http.Pool`/`FetchRequest` removed, `CACHE_FORMAT` 37, `blood rewrite --to 0.0.24 --from 0.0.23 --apply`.

## How to use this

1. Load the `blood` skill before editing `.blood` files; read `references/{language,errors,traps}.md` when hitting a new compile/ownership error.
2. For exact signatures under the pinned compiler run `blood guide <topic>` / `blood map --sig`; do not rely on dev-only guide changes until Redspine upgrades.
3. Re-check this reference on each Blood upgrade and daily ecosystem check; the daily note records release/ecosystem changes and this file records what agents should do.
