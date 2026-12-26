# 13 — Blood ecosystem update (2026-12-26)

**Investigated:** 2026-12-26  
**Scope:** daily check for Redspine: latest Blood release/tag and changes since `.blood-version` (v0.0.23), community updates since [note 11](11-blood-ecosystem-2026-12-25.md), and comparison with the latest survey [note 12](12-blood-ui-design-survey-2026-12-25.md).  
**Tags:** `[V]` locally verified here, `[C]` repo/release/API claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to **Blood v0.0.23** (`.blood-version`; local compiler `blood 0.0.23`). Latest Blood release is **v0.0.24**.

---

## 1. Bottom line

- **Blood v0.0.24 is released** (2026-12-26T19:17:25Z, target commit `41b020de0f8213cccfbd1d538d937ca0eb4b9c1a`, non-prerelease). GitHub compare `v0.0.23...v0.0.24` reports **1,026 commits ahead**; the release body lists migration/CLI, stdlib, toolchain/perf and substantial ownership/soundness changes `[C]`.
- **Upgrade is deliberately non-trivial:** v0.0.24 ships 135 migration rules (57 `.Rename`, 78 `.Note`) and a `blood rewrite --to 0.0.24 --from 0.0.23 --apply` pass; ownership rules for borrowed values and read-only slices tightened, and `pkg/ui` now builds on `pkg/motion`, `pkg/color` and `pkg/gpu` `[C]`.
- **Blood Bank now indexes 1,001 packages** (checked 2026-12-26T00:39:12Z on Blood 0.0.23). Redspine statuses: `redspine_android_core`, `redspine_client`, `redspine_sync_store` and `redspine_web` all **work**; `redspine_android` now resolves/installs but its external `blood check` **fails** on the `Pdfium` provider requiring `.Unsafe` `[C]`.
- **`neiii/awesome-blood` is up to 190 entries** (94 programs, 71 libraries, 13 tooling, 8 resources, 4 articles). Versus the 160-entry snapshot behind note 11, there were 44 additions and 14 removals (mostly the archived standalone adonm HTML/CSS/layout repos replaced by `adonm/blood-web`) `[C]`.
- **Active donors:** `adonm/blood-web` reached **v0.12.0** (Sprint 14 WPT round 2, 83.9% / 1,914 of 2,280, 0 regressions); `luisfelipeluis49/blood-pdf` has new commits on 12-25/12-26 (comparison page, blend-mode fix, Lato nightly pages), latest tagged release still v0.2.7 `[C]`.
- **Topic growth continues:** GitHub `topic:blood-lang` now reports **829 repositories** (342 in note 11). New Android/UI/test-adjacent projects worth watching: `tuancookiez-hub/bone-native`, `fairly-certain/cradle`, `javadroid/blood-emu`, `tunnckoCoreHQ/hyper-blood`; none are immediate dependencies `[C]`.

---

## 2. Blood v0.0.24

Release: <https://github.com/anomalyco/blood/releases/tag/v0.0.24>  
Linux x86-64 archive SHA-256 (from release body): `e17a873659d8efbc8b772a50fdfda5d4caa34918f03d69b7bbc519028aceda94` `[C]`.  
`api-diff.txt` and `UPGRADE.md` are attached assets.

### Highlights `[C]`

- **Migration and CLI:** `blood rewrite --to` (#6254), typed `.Replace` rules (#6641), `leading-dot` pass (#6848), O(1) `blood --version` (#6838), installer release-doc hints.
- **Math/stdlib:** `f32` sin/cos, `f64.atan2`, `f64.erf` within 1 ULP; `f32.exp` subnormals; `Mat3`/`Mat4` `f64` det; zero-copy native `std.text.into_bytes`.
- **Toolchain/perf:** ELF64 `NT_GNU_BUILD_ID` identity (#6705), Linux release `-shared` sysroot linking (#6543), asm-free Linux `.blood.deplibs` for `pkg/ui` (#6534), parallel linux-arm64 release build (#5553), Windows `.ico`/`VERSIONINFO`.
- **Hardening:** stricter ownership for borrowed handles, callbacks, non-text constants and read-only results; external `@derive` output bounded by writer grants; sealed `priv` trait ops; restricted raw `std.tasks.Tasks` lifecycle ops; 48-bit buffer-cap check; TLS deny set keyed on `TBSCertificate`; `pkg/quic` SAN-only host checks; `pkg/http` HTTP/2 late-reset handling; `pkg/bsqlite` sidecar mode inherited from main DB fd.

### Breaking changes relevant to Redspine `[C]`

- Taking an owning/linear part from a borrowed value now requires `.clone()`; writing through a returned read-only slice/cut is refused (use `.view_of_mut()`); generic `mut` root clones keep wrapped views read-only.
- External `@derive` wrappers calling another helper with `needs` require a grant; raw `std.tasks.Tasks` lifecycle ops require `std`/compiler or a local `ffi` package.
- `--frozen` means locked + offline; use `--read-only-store` for read-only stores. `blood lint --json` changes to `schema_version: 1` + `findings`.
- Type names `Self`/`r#Self` and root-namespace primitives are rejected on `struct`/`enum`/`trait`/`service`/`type`.
- API removals/changes: `http.Pool`/`FetchRequest` removed; `otel` uses `std.log` trace IDs; `pkg/ui` now uses `pkg/motion`, `pkg/color`, `pkg/gpu`; `pkg/config` TOML arrays replace layers; `binfmt.IsaKind` split; `std.sim.SimFs` sealed; `pkg/image` 4:4:4 JPEG rounding; `pkg/vt` `HT`/`CHT` keep `pending_wrap`.
- Version/cache: `CACHE_FORMAT` 37 (was 36), `seal` v35, `selection` v29, `facts-sig` v16, `solved-unit` v21, `hot_state_abi` v10. Stage-1 linux-x86_64/macos-arm64 omit `(#hash)` in `--version` (#5618/#6838).
- **Upgrade recipe from release body:**

```sh
export BLOOD_TOOLCHAIN=local
blood pkg update
blood rewrite --to 0.0.24 --from 0.0.23
blood rewrite --to 0.0.24 --from 0.0.23 --apply
```

Main had already moved past the release by 19:57Z (latest observed commit `d6681ea4`); stay on tagged v0.0.24 rather than a dev commit `[C]`.

### Assessment for Redspine `[I]`

- **Plan a dedicated v0.0.23 → v0.0.24 upgrade** rather than mixing it into the current Android client/parity work: bump `.blood-version`, refresh root `package.lock`, refresh the vendored `packages/android/host/pkg/ui/**` (UI package dependencies changed to `pkg/motion`/`pkg/color`/`pkg/gpu`), run the rewrite migration under `BLOOD_TOOLCHAIN=local`, then run `blood check`/`blood lint`, full gate and Android emulator suites.
- Expect ownership/callback fallout in our FFI-heavy Android host and server bridges; keep v0.0.23 as rollback until the full gate is green.
- No local Redspine test against v0.0.24 was run in this daily check; current local compiler is `blood 0.0.23`.

---

## 3. Community and donor updates

| Item | Change (since note 11) | Relevance / action |
|---|---|---|
| `neiii/awesome-blood` | 190 entries (94/71/13/8/4), +30 net vs the 160-entry snapshot; 44 added, 14 removed; pushed 12-26T18:49Z | Consolidation is visible: standalone `adonm/blood-html`/`blood-css`/`blood-layout` entries removed, `blood-web` added. New relevant entries: `blood-data`, `blood-sql`, `blood-contrib`, `partial_json`, `blood-compat`, `blood-apidiff`, `blood-bindgen` |
| `consolelabs/bloodbank` | Index **1,001** packages, checked 2026-12-26T00:39Z on Blood 0.0.23; `redspine_client` works; `redspine_android` status is now **fails** (not no-install): `service_wiring` cannot provide `redspine_android.Pdfium` because the package lacks `.Unsafe` (at `abi.blood`'s `android_close`) | Our `scripts/package_smoke.py` already expects external `redspine_android` checks to be refused; Blood Bank counts it as a failure. Decide whether to split platform providers or document the external-check limitation; re-check after next push |
| `adonm/blood-web` | **v0.12.0** released 2026-12-25T10:39Z: Sprint 14 WPT round 2 **83.9%** (1,914/2,280), 0 regressions; repo pushed 12-26T14:14Z; Apache-2.0 | Supersedes archived standalone donor repos. Our vendored `blood_html` (`adonm/blood-html` v0.3-era) remains behind; evaluate `pkg/html` v0.12 against the EPUB corpus/fuzz later, not in this daily check |
| `luisfelipeluis49/blood-pdf` | Latest tagged **v0.2.7**; new commits 12-25/12-26: site benchmark page, `mix-blend-mode` keyword handling, Lato nightly pages; MIT | Print/PDF donor; low direct v1 relevance; watch fixes if we need PDF text/layout |
| `satyakwok/partial_json` | New awesome entry; MIT; experimental streaming/incremental JSON reader | Potential fit for large/streaming JSON APIs later; experimental, do not adopt now |
| `yuseferi/blood-compat`, `blood-apidiff`, `blood-bindgen` | New tooling entries; MIT; `blood-compat` type-checks projects across Blood releases, `blood-apidiff` reports breaking API changes, `blood-bindgen` generates Blood bindings from C headers | Useful for the v0.0.24 migration/CI and FFI audit; evaluate `blood-compat` when bumping |
| `tuancookiez-hub/bone-native` | MIT, created 12-25, 65 stars, pushed 12-26; "iPhone and Android apps in pure Blood. No Swift, Java, Kotlin or JavaScript files." | New Android packaging/native-app reference; inspect host model later, no dependency |
| `fairly-certain/cradle` / `javadroid/blood-emu` | Apache-2.0 mobile device launcher/CLI; MIT WHPX hypervisor + Android emulator, both new 12-26 | Potential Android CI/emulator tooling; very early, watch only |
| `six-tech/BTaffy` / `tunnckoCoreHQ/hyper-blood` | Taffy-derived CSS layout engine; MIT web framework/server/OpenAPI/MCP/auth | Layout donor has no license metadata -> do not copy; `hyper-blood` not needed for our Blood-native server |
| GitHub `topic:blood-lang` | **829** repositories (342 in note 11), with active new AI-agent/dev-tool and media projects | Ecosystem growth; most are not relevant to Redspine v1 |

---

## 4. Follow-ups `[I]`

1. **v0.0.24 upgrade plan:** create a dedicated branch/commit after current client-parity work; refresh `.blood-version`, root lock, vendored `pkg/ui`/Android host; run the 135-rule rewrite migration; fix ownership/callback fallout; rerun full gate + Android emulator suites.
2. **Redspine external package status:** fix or document `redspine_android`'s Blood Bank check failure (Pdfium provider `.Unsafe` wiring) and verify `redspine_client` remains indexed after the Android Phase 2 changes are pushed.
3. **Donor tracking:** replace archived adonm standalone links with `adonm/blood-web`; evaluate `pkg/html`/**v0.12.0** and `partial_json` only when a concrete ingest/reader need arises.
4. **Tooling watch:** try `blood-compat`/`blood-apidiff` on the v0.0.24 bump; track `cradle`/`blood-emu` for Android test automation.
5. **Stay released:** v0.0.24 is fresh (hours old) and main already has post-release commits; pin v0.0.24 tag, not dev.

---

## Sources checked

- Blood API: `releases?per_page=3`, `releases/latest`, `compare/v0.0.23...v0.0.24`, `commits?per_page=5`; release body and assets (2026-12-26).
- `https://bloodbank.console.so/index.json` (1,001 packages, checked 2026-12-26T00:39:12.455Z, Blood 0.0.23).
- `neiii/awesome-blood` `projects.json` current (190 entries) and snapshot `cd786a9260239ab70dfe891445fa4e7bdacd6d8c` (160 entries, 2026-12-25 before 05:00Z); commits API.
- Repo/API metadata and commits for `adonm/blood-web`, `luisfelipeluis49/blood-pdf`, `adonm/blood-sql`, `adonm/blood-data`, `satyakwok/partial_json`, `yuseferi/blood-compat`, `andcross-studio/{man-ui,blood-bank,blood-note}`, `pcstyleorg/bloody-markitdown`, `tuancookiez-hub/bone-native`, `fairly-certain/cradle`, `javadroid/blood-emu`, `six-tech/BTaffy`, `tunnckoCoreHQ/hyper-blood`.
- GitHub search `topic:blood-lang` (829 repos) and targeted Android/reader/layout/BM25/server queries.
