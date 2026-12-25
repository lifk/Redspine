# 11 — Blood ecosystem update (2026-12-25)

**Investigated:** 2026-12-25  
**Scope:** daily check for Redspine: latest Blood release/tag and changes since `.blood-version` (v0.0.21), community updates since [note 09](09-blood-ecosystem-2026-12-24.md), and comparison with [note 10](10-scrolling-and-reader-patterns.md).  
**Tags:** `[V]` locally verified here, `[C]` repo/release claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to **Blood v0.0.21** (`.blood-version`); note 09 checked 2026-12-24 before v0.0.22.

---

## 1. Bottom line

- **Blood v0.0.22 is now the latest release** (published **2026-12-24T05:33:25Z**, release commit `0d07ddcf89721ce27cff19f8a346029fc0f28937`). It is **194 commits ahead of v0.0.21**, with compiler/package hardening and substantial Android UI fixes; Redspine has **not** been bumped from v0.0.21 yet.
- **adonm's pure-Blood HTML/CSS/layout stack has been consolidated into `adonm/blood-web`** (Apache-2.0, created 2026-12-24T05:04:34Z, already **v0.11.0** on 2026-12-25T05:53:18Z). The standalone `blood-html`, `blood-css` and `blood-layout` repos were archived at 2026-12-24T06:43Z and now live as `pkg/html`, `pkg/css`, `pkg/layout` plus JS/paint/WebIDL/storage/IPC/browser packages. `blood-html` reached **v0.4.0** (100% official html5lib-tests, 1,792/1,792 `[C]`) before archival; `blood-css` v0.5.1 and `blood-layout` v0.6.2 preceded the merge.
- **Blood Bank now indexes 797 packages** (checked 2026-12-25T01:03:55Z; up from 511 in note 09). Redspine statuses improved: `redspine_android_core`, `redspine_sync_store` and `redspine_web` all report **works**; `redspine_android` still **no-install** because the externally fetched repo's `workspace.blood` does not resolve the `redspine_android_core` dependency (indexed at commit `d6b8e2a`, before latest changes).
- **awesome-blood is at 160 entries** (69 programs, 70 libraries, 10 tooling, 3 articles, 8 resources), up from 119 in note 09. New/relevant additions include `venna`, `telegram-bot.blood`, `libphonenumber.blood`, `html-sanitizer.blood` and `blood-brotli`.
- **Other active donors:** `andcross-studio/man-ui` v0.0.2 (sticky section headings), `luisfelipeluis49/blood-pdf` v0.2.7 (background images with headers/footers/margin boxes), `pcstyleorg/bloody-markitdown` v0.3.2 (Linux ARM build); `blood-note` and `blood-bank` had no commits since 12-24.
- **Dev after v0.0.22** already has further changes (1,151 commits ahead/diverged in compare; includes Android 32-bit `blood_cnfds_t` #5215 on 12-25, touch scrolling/fling, ReturnKey.Search/Go and new compiler/UI fixes), but is not a release.

---

## 2. Blood v0.0.22 (latest release)

Release URL: <https://github.com/anomalyco/blood/releases/tag/v0.0.22>  
Linux x86-64 archive SHA-256 (from release body): `f2189452575967f00d754e8a9c67dc6a915f9d8e8110b65514dcf52547e20b7b` `[C]`.

### Highlights from the release notes `[C]`

- **Compiler/encapsulation:** cross-package `priv` struct field reads are now enforced (`sealed_field_read`); public accessors added for affected std packages. `std.dbg` and `std.test.expect_at` require site values from `std.dbg_site()`; test `assert` routes to the built-in check.
- **Filesystem/storage hardening:** `std.sys.Stat` reports `nlink`; `std.sys.Fs.read_regular_bounded_fd` and `std.Ord` for `FileId`; `pkg/bsqlite` rejects hard-linked mutable sidecars and seals `ShmMap`; `pkg/kv` validates writable file identity; `pkg/git` dedupes pack indexes by file identity.
- **Networking/TLS:** `pkg/tls`, `pkg/quic`, `pkg/pg`, `pkg/redis` and `pkg/http` reject ambiguous numeric IPv4 spellings before DNS/SNI matching; HTTP/2 bounds HPACK dynamic-name work.
- **Data/terminal/installer:** `pkg/arrow` enforces record/buffer budgets; `pkg/vt` bounds Kitty image reclamation/ID allocation; POSIX/Windows installers verify/extract from a single snapshot.
- **Android/UI fixes included on dev since v0.0.21:** native editor positioning over Blood fields (#2991), keyboard/system-bar insets (#2963), accessible scroll targets/reading order (#3001), editor actions/selection through Blood (#3013), touch sample timestamps (#3024), swapchain sizing from window (#3071), app fonts loaded from APK assets on first use (#3084), Android text field for focused Blood editor (#3114), Blood controls exposed to Android accessibility services (#3126), plus various UI Linux/macOS/Windows fixes. Note v0.0.22 includes **revert #3056** of #2925 and #2898 (screen-reader View host / swapchain resize) hours before release; treat those a11y paths as unstable.

### Breaking changes / upgrade checklist `[C]`

- Cross-package `priv` field reads rejected: use new accessors (`cli.Hit.os_path`, `diff.Window.*`, `regex.Matcher.*`, `ui.engine.SemTree.name_bytes`, `ui.doc.Document.text`, `vt.KittyStack.len`, etc.).
- `pkg/bsqlite.ShmMap` sealed; read via `len` / `load_u32_le`.
- `pkg/regex.PatternInfo` adds five required public fields.
- `std.dbg_site` / `std.test.expect_at` site-value rule; `pkg/tls.looks_like_ipv4`; `pkg/quic` now has `caps: [.Net, .Clock, .Fs]` (consumers must grant `.Fs`); `std.sys.Stat.nlink` / `read_regular_bounded_fd` / `FileId` `Ord`; custom `std.sys.Fs` layers must report real `nlink` and file IDs; `pkg/http.HpackError.WorkLimit`; `pkg/git.resolve_object_path`.
- Cache/store vintage: `CACHE_FORMAT` 33 → 34 and `SIG_HASH_DOMAIN` `b2.sig.v15` → `v16` (query caches invalidated cleanly).

### Assessment for Redspine `[I]`

- v0.0.22 is a strong next pin for Redspine: it includes Android font loading (#3084), IME/editor fixes, insets, swapchain and accessibility/reading-order work that overlap our current Android/WebView UI work, plus bsqlite/TLS/IPv4 hardening relevant to the server.
- Before bumping: refresh `.blood-version`, root/nested/spike `package.lock`, and vendored `packages/android/host/pkg/ui/**`; then fix any `sealed_field_read`, `std.sys.Fs`/`Stat` layer, `pkg/quic` `.Fs` grant or `HpackError` exhaustiveness fallout; rerun `blood check`, server/web/sync tests, live suites and Android core + APK + emulator suites. Do **not** treat the reverted #2925 a11y path as a stable feature yet.
- v0.0.22 is already used by `adonm/blood-bm25`; no local Redspine test against v0.0.22 was run in this daily check.

---

## 3. adonm/blood-web consolidation and donor status

- **`adonm/blood-web`** — "Pure-Blood (zero unsafe) modular web engine workspace: HTML5, CSS3/4, Layout, Paint, ES2025 JS + Web APIs, WebIDL, Storage, IPC & Headless Browser"; Apache-2.0; created 2026-12-24T05:04:34Z; **v0.11.0** at 2026-12-25T05:53:18Z (Sprint 13 WPT, 3,821 WPT files, 0 lint). Packages present: `pkg/{browser,browser-ipc,css,html,js,layout,paint,web-cap,web-storage,webidl}`.
- **Archived standalone repos:** `adonm/blood-html`, `blood-css`, `blood-layout` archived 2026-12-24T06:43Z with redirect notes to `adonm/blood-web`. Before archival: `blood-html` v0.4.0 (commit `5f9ff8b5`, 100% official html5lib-tests 1,792/1,792 `[C]`, 125+ MB/s parser), `blood-css` v0.5.1 (CSS Conditional Rules L3/L4 `@supports`, Selectors L4 bucketing, faster parsing), `blood-layout` v0.6.2 (v0.6.0 CSS Flexbox conformance: 93% WPT files, 98.9% subtests, 100% layout geometry `[C]`).
- **`adonm/blood-bm25`:** commit `7da001b2` (2026-12-24T07:14Z) upgraded toolchain/packages to Blood v0.0.22; no new feature commits since note 09.
- **Impact on Redspine:** our adopted `adonm/blood-html` v0.3.0 pin is behind v0.4.0 and its standalone repo is archived. Update third-party references to the `adonm/blood-web` monorepo (`pkg/html`, `pkg/css`, `pkg/layout`) and evaluate the v0.4.0 HTML parser (and CSS/layout packages) against the EPUB corpus/fuzz suite before adopting; keep the current pinned tag working check in `packages/android/core`.

---

## 4. Other ecosystem updates

| Item | Change | Relevance |
|---|---|---|
| `andcross-studio/man-ui` | v0.0.2 (2026-12-24T08:03Z): heading stays at top of long section | Long-list/windowing/accessibility pattern donor for Android catalog/reader |
| `luisfelipeluis49/blood-pdf` | v0.2.7 (2026-12-24T23:06Z); fixes background images with headers/footers/margin boxes, SVG text reset; PR #54 merged | Print/PDF donor; low direct v1 relevance (fixed-layout/PDF print) |
| `pcstyleorg/bloody-markitdown` | v0.3.2 (2026-12-24T15:39Z): Linux ARM build | Document conversion donor; not core v1 |
| `neiii/awesome-blood` | 160 projects (69 programs / 70 libraries / 10 tooling / 3 articles / 8 resources); recent additions `venna`, `telegram-bot.blood`, `libphonenumber.blood`, `html-sanitizer.blood`, `blood-brotli` | Ecosystem growth; `html-sanitizer` may be worth evaluating for metadata/HTML rendering if license fits |
| `consolelabs/bloodbank` | Index **797** packages at 2026-12-25T01:03:55Z (commit `a7d00c86`); Redspine: `android_core` works, `sync_store` works, `web` works, `android` still no-install | Fix external Android package workspace resolution; recheck index after next push |
| GitHub `topic:blood-lang` | **342 repos** total in search at check time (up from 174 in note 09) | Continued rapid growth; most not directly relevant |
| `andcross-studio/blood-note`, `blood-bank` | no commits since 2026-12-24 check | Still early donor patterns (line breaking / offline app store) |

---

## 5. Follow-ups `[I]`

1. **Plan the v0.0.21 → v0.0.22 upgrade** (separate branch/PR): bump compiler/locks/vendored Android host, address the breaking list above, rerun full offline+Android verification and emulator PDF/EPUB/base runtime suites; re-evaluate the reverted a11y changes.
2. **Migrate donor references:** replace archived `adonm/blood-html` / `blood-css` / `blood-layout` links with `adonm/blood-web` paths and test `pkg/html` v0.4.0 against the EPUB corpus; examine `pkg/css`/`pkg/layout` for reader layout experiments (note 10 scrolling/layout work).
3. **Fix `redspine_android` external install:** ensure a fetched Redspine package can resolve `redspine_android_core` (workspace member/package lock) so Blood Bank reports `works`; re-run package install smoke.
4. **Watch dev-only Android fixes** (32-bit `blood_cnfds_t` #5215, touch/fling, ReturnKey variants) for the next tag; do not pin an unreleased dev commit without a rollback plan.

---

## 6. Sources checked (2026-12-25)

- GitHub API: `anomalyco/blood` releases/tags/commits/compare (`v0.0.21...v0.0.22`, `v0.0.22...dev`), repo stats (10,190 stars / 353 forks / 2,032 open issues+PRs; pushed 2026-12-25T07:59:57Z).
- GitHub API commits/tags/contents for `adonm/{blood-html,blood-css,blood-layout,blood-bm25,blood-web}`, `andcross-studio/{blood-note,blood-bank,man-ui}`, `luisfelipeluis49/blood-pdf`, `pcstyleorg/bloody-markitdown`, `neiii/awesome-blood`, `consolelabs/bloodbank`.
- `https://bloodbank.console.so/index.json` (797 packages, checked 2026-12-25T01:03:55.151Z).
- `neiii/awesome-blood` README/projects.json (160 entries).
- GitHub Search API `topic:blood-lang` total count (342).
- No local Blood v0.0.22 run or Redspine code changes were made during this daily check.
