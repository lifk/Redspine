# 17 — Blood ecosystem update 2026-12-29

**Date:** 2026-12-29  
**Scope:** daily Redspine check: latest Blood release/tag vs `.blood-version`, community/ecosystem changes since [note 16](16-blood-ecosystem-2026-12-28.md), and new/updated Blood skills/docs for coding agents.  
**Tags:** `[V]` checked via API/local files, `[C]` upstream/README claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to **Blood v0.0.25**; latest published release is **v0.0.26**.

---

## 1. Bottom line

- **Blood v0.0.26 is released** (2026-12-28T19:13:20Z, tag commit `5e39bf1d`), **1,695 commits ahead of v0.0.25**. Redspine still pins v0.0.25, so an upgrade is available but **not yet applied** `[V]`.
- v0.0.26 is a **broad compiler/stdlib/package release with breaking changes**, not a patch: silent `{ CONST }` pattern binding change (#7118), `wyhash` digest and `kv` SST v4 incompatibility, dropped `std.bytes.Writer`, `std.Storable` on generic functions, dropped `blood daemon`, enum/package removals/renames, cache/wire/form version bumps, plus highlights `tls.Tls`/`crypto.Crypto` (including Linux OpenSSL 3 backends), Brotli, OTLP/gRPC, `Image16`/TGA/TIFF, `pkg search`, auto-fetch deps `[V]`.
- **Recommended action:** plan a dedicated v0.0.25 → v0.0.26 upgrade when the tree is quiet; use the `blood rewrite --to 0.0.26 --from 0.0.25` migration and keep v0.0.25 as rollback until `blood check`, tests, full gate and Android suites pass `[I]`.
- **Community:** 197 new `topic:blood-lang` repos since 2026-12-28T08:00Z; `awesome-blood` unchanged at 204; Blood Bank re-indexed **2026-12-29T03:46Z on Blood 0.0.26 with 1,447 packages** (from 1,352 on 0.0.25) `[V]`.
- **Skills/docs:** global `blood` skill refreshed to `0.0.26-dev-2026-12-29` (labels its syntax snapshot v0.0.26); docs add `blood pkg search`, `update --check`, package/std lookup, rewrite/upgrade workflow, FFI/unaudited-TLS notes, style/error/skill drift fixes. `docs/agents/blood-reference.md` updated for v0.0.26 `[V]`.

---

## 2. Blood v0.0.26

Release: <https://github.com/anomalyco/blood/releases/tag/v0.0.26>  
Upstream stats at check: **20,843★ / 890 forks / 3,616 open issues+PRs**; `v0.0.26...dev` diverged (605 ahead on dev / 68 tag-side commits); stay on the released tag.

### Upgrade recipe `[C]`
```sh
export BLOOD_TOOLCHAIN=local
blood pkg update
blood rewrite --to 0.0.26 --from 0.0.25
blood rewrite --to 0.0.26 --from 0.0.25 --apply
```
Edit `deps`/`caps` and enum variants by hand; `api-diff.txt` is attached to the release.

### Breaking/silent changes relevant to Redspine `[C]`
- **Pattern binding (#7118):** `{ CONST }` in struct/variant patterns (`match`, `is`, `let`, `catch`, `quote`) now always binds a local `CONST`, never a `const`/unit variant. Write `{ CONST: CONST }` to match one.
- **`wyhash`/`WyHash`** digests change on non-zero input; `kv` SST v4 rejects v3 with `Error.Corrupt`; `gpu` `CacheHeader` misses (#9953).
- **Language/compiler:** rejects undeclared package refs, deps outside `internal/`, unconstrained `impl` params, non-C `extern` returns, bare primitive/param `fails`, `for` binder viewness, bad `@std.Name`, phantom-generic derives, `abi.C` `_blood_abi_*`; dependency `entry` is not a root.
- **CLI/store:** drops `blood daemon`/`BLOOD_DAEMON*`; `map` exits 1 if missing; `guide` reads `share/guide/`; `test --list` plan-only; min pin 0.0.26; `CACHE_FORMAT` 43, `WIRE_VERSION` 32, `FORM_VERSION` 5, `hot_state_abi` v13.
- **Std/packages:** drops `std.bytes.Writer` (use `Vec<u8>`), `Blake3.push_subtree_cv`, `pal_watch_linux_add_watch_batch`; renames `MmapAdvice`/`FileAdvice` → `AccessAdvice`, `gzip.Bits` → `deflate.Bits`, `Compression.None` → `Identity`; `std.Storable` on 13 generic fns; `otel.http` replaces `log.otlp`/HTTP; `ClientReactorCore` error changes; `image.{Format,Raster}.{Tga,Tiff}` added; `terminal`/`tui` open needs `Env`; many internal/UI field removals.
- **Highlights:** `tls.Tls`, `crypto.Crypto`, `tls.openssl`/`crypto.openssl` Linux OpenSSL 3 backends, redacted `std.crypto` JSON/`Show`, Brotli, OTLP/gRPC, `Image16`/TGA/TIFF, `f64` math, `NonEmptyVec`, `Option.cloned`, `Bytes.with_vec`, `pkg search`, auto-fetch deps, `--pass drop-batches`.

### Assessment `[I]`
- Dedicated upgrade branch/commit after current work settles; refresh root `package.lock`, vendored `packages/android/host/pkg/ui/**`, and check `pkg/ui`/Android host against v0.0.26 (the release drops/renames several UI items and adds `text.font`/new image formats).
- Before coding the bump, checkpoint the current tree; run `blood check` + `blood test` with v0.0.26, then full gate and Android emulator suites. Watch for `{ CONST }` patterns and removed APIs.
- **Dev-only after v0.0.26:** pure-Blood `text.font` TrueType/OpenType parser (#3534); `bsqlite`/`sql.sqlite` `OpenBytes`/`export_bytes` (#11390); HTTP chunked-trailer/HTTP1.0 Transfer-Encoding rejection; pure-Blood Parquet writer; Android `Editor.hold_ime`/font/input + reader-scroll fixes; extra guide fixes.

---

## 3. Community and docs since note 16

- **197 new `topic:blood-lang` repos** since 2026-12-28T08:00Z; **131** new repos match `"blood-lang" in:readme`; `awesome-blood` steady at **204 entries** `[V]`.
- **Blood Bank:** re-indexed **2026-12-29T03:46:53Z on Blood 0.0.26**, **1,447 packages** (up from 1,352 on 0.0.25). Redspine check from note 16: 4 packages work, `redspine_android` external check still fails on `Pdfium` `.Unsafe` `[C]`.

| New project | License | Why it matters |
|---|---|---|
| [fondpeacecrazy/bloodsearch](https://github.com/fondpeacecrazy/bloodsearch) | MIT | In-memory typo-tolerant BM25 search engine (0.61 MB, CLI); possible search donor/benchmark vs our FTS+BM25 |
| [danieljohnmorris/blood-mw](https://github.com/danieljohnmorris/blood-mw) | MIT | Pure-Blood `caps: []` HTTP middleware/security pack: GCRA rate limiter, AES-256-GCM sessions, CSRF/CORS, RFC 9111 cache (crypto unaudited) |
| [AkashPriyadarshii/blood-jni-android](https://github.com/AkashPriyadarshii/blood-jni-android) | MIT | Minimal Kotlin/Android JNI bridge for Blood v0.0.26 cdylib (arm64-v8a, API 28+, 16 KB ELF aligned); reference for our JNI packaging |
| [PauloFranco/hemodoc](https://github.com/PauloFranco/hemodoc) | MIT | Pure-Blood web/PDF crawler + structured document extractor; possible metadata/ingest reference |
| [alexxuyang/spy.blood](https://github.com/alexxuyang/spy.blood) | MIT | Typed spies/synchronous mocks for Blood tests |
| [dodyg/sangue-syndication](https://github.com/dodyg/sangue-syndication) | MIT | Pure-Blood RSS 2.0/Atom 1.0 parser+writer; potential feed/OPDS-adjacent donor |
| [Xxcreepz/blood-syshttp](https://github.com/Xxcreepz/blood-syshttp) | MIT | HTTPS via system libcurl/WinHTTP with no C sources; alternative egress reference |
| [ItIsCuthNotCup/bloodbag](https://github.com/ItIsCuthNotCup/bloodbag) | Apache-2.0 | Agent skill/plugin that reconfigures coding agents to default to Blood; evaluate against official skill |
| [falabellamichael/blood-skill](https://github.com/falabellamichael/blood-skill) | MIT | Codex-oriented Blood skill with offline API lookup/diagnostics; community reference |

- **Official docs/skills since 12-28:** refreshed `blood` skill to `0.0.26-dev-2026-12-29`; v0.0.26 skill now labels v0.0.26 snapshot; docs cover `blood pkg search`, `update --check`, rewrite/upgrade workflow, package/std lookup, VM caps/char literal range/TOML datetime seconds, FFI security/shareable externs, unaudited TLS warning, style/error drift fixes. `docs/agents/blood-reference.md` updated with the release and pending upgrade.

---

## 4. Follow-ups `[I]`

1. **Plan the v0.0.26 upgrade** as a dedicated, reversible change (rewrite migration + lock/host refresh + full gate/Android suites); don't mix it into active feature work.
2. Check our code for v0.0.26 hazards: `{ CONST }` patterns, `std.bytes.Writer`, generic `Storable` bounds, removed `paint/ui` APIs/renames; refresh vendored Android host against v0.0.26.
3. Note Blood Bank moved to **0.0.26** with 1,447 packages; re-check Redspine entries after the upgrade push.
4. Evaluate `bloodsearch` (search donor), `blood-jni-android` (JNI packaging reference), `spy.blood`/`blood-replay` (testing), `blood-mw` (HTTP security patterns), `bloodbag`/`blood-skill` (agent skills) only as needed; no immediate dependency.
5. Stay on tagged v0.0.26, not post-release dev commits.

---

## Sources checked

- GitHub API: `anomalyco/blood` releases/tags/compare v0.0.25...v0.0.26 and v0.0.26...dev, release body, dev commits since 2026-12-28T19:13Z, `skills/blood` + `docs/guide` commits since 2026-12-28.
- GitHub search: `topic:blood-lang created:>2026-12-28T08:00Z`, `"blood-lang" in:readme created:>...`; repo metadata/licenses for new projects.
- `neiii/awesome-blood` projects.json (204 entries); `https://bloodbank.console.so/index.json` (checked 2026-12-29T03:46:53Z, 0.0.26, 1,447 packages).
- Skill refresh from upstream `dev` into `~/.config/opencode/skills/blood/` (tracked as `0.0.26-dev-2026-12-29`); `docs/agents/blood-reference.md` updated.
