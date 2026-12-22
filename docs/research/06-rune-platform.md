# 06 — Rune platform assessment (for Rust reference implementation)

> **Post-decision note (owner, 2026-12-22):** after the Blood v0.0.19 release the owner set **Blood-first** as the project rule (Sanguine exists to test Blood; missing pieces get built or ported). Rune is no longer the baseline UI: Blood `pkg/ui` (web and Android targets) is the first choice, and Rune/Rust become donor/fallback only. This note remains the evidence for Rune's capabilities and the fallback platform gaps; see design docs 03/05 and ADR-006/016.

**Checked:** 2026-12-22 against the local checkout `/home/luis/Projects/rune` at commit `b81dcab121caf9adcac62bccc5574069273ea5e2` (dev, 2026-12-19) and upstream `github.com/anomalyco/rune` docs.  
**Tags:** `[V]` verified from local source/docs · `[C]` vendor claim/README statement · `[I]` inference for Sanguine · `[R]` risk/unknown to spike.  
**Why this note exists:** the owner directed that the server, web admin and Android app use **Rust**, with **Rune** as the UI framework, to make the reference implementation easier to port to Blood. This note records what Rune supports today so the revised design does not assume capabilities it lacks.

---

## 1. What Rune is

- **A native GPU-rendered Rust UI framework** (MIT, © Anomaly) with its own renderer, text stack, layout and motion. Views are plain Rust functions returning an element tree (`fn view(&State, &mut Cx) -> El`); state lives in the app; views are not HTML. `[V: README.md, crates/rune/README.md]`
- **Targets:** macOS, Windows, Linux, iOS, Android and the web. `[C: README]`
- **Not a webview/Electron wrapper.** Each target has a first-party renderer and host; the web build is a wasm app drawing into a canvas. `[V: WEB.md, ARCHITECTURE.md]`
- **Pre-release:** apps pin a `dev` git revision (the project's supported consumption model; crates.io `0.0.0-dev.N` snapshots also exist). No vendored crates or `[patch.crates-io]` entries are required. The repo asks apps to align every Rune line to one URL and rev and has a pin-check script. `[V: README, crates/rune/README.md]`
- **CLI and tooling:** `rune new`, `rune dev`, `rune check`, `rune bundle`; Android packaging via `rune android build` (`--abi`, `--compact`, `--minify`); web builds via Rune's web-build pipeline (`--dual-gpu`, `--split`, `--size-report`). `[V: README, ANDROID.md, WEB.md]`
- **Components and text:** `rune-kit` components; text shaping/line breaking via Parley; justify, hanging indent, direction per paragraph, selectable text, selection groups, caret browsing, field selection rects, HTML clipboard. `[V: AGENTS.md, crates/rune/README.md, docs/api-index.md]`
- **App runtime primitives:** off-thread work (`rune::Latest`, `rune::task::spawn/serve`), explicit state machines (`rune::machine`), tracked state/selectors/regions, virtual rows, memoisation, bounded caches. `[V: crates/rune/README.md]`
- **Testability:** every app can run headless; `--snap` renders PNGs without a display server; the element tree can be dumped and scripted input driven; debug builds expose the headless CLI, and Android/iOS expose the inspect socket for tree/snapshot/input inspection. `[V: README, crates/rune/README.md, ANDROID.md]`

**Sanguine reading:** Rune fits the UI layer well and its headless mode is a strong verification tool for both UIs. Pinning a rev is mandatory and API churn is expected; it is not a stable 1.0 dependency. `[I/R]`

---

## 2. Android target

**Architecture** `[V: ANDROID.md, AGENTS.md]`:
- Rune runs natively without `winit`'s event loop at runtime. A small Kotlin host (`dev.rune.RuneActivity`, `dev.rune.RuneView`) owns an Android `SurfaceView` + `Choreographer`, and drives Rune's `LayerHost` directly over the native window via JNI. Rust lives in `crates/rune/src/platform/android/`; the Kotlin host lives in `crates/rune/android/src/main/java/dev/rune/`.
- Rust apps compile as `cdylib` and export the entry with `rune::android_main!(start)`. The manifest declares `dev.rune.RuneActivity` with `dev.rune.lib_name`, a NoActionBar theme, and soft-input `adjustNothing`.
- Examples: `examples/android-hello` (minimal app: switch, text input, insets, dark mode, Back) and `examples/android-gallery` (touch, scrolling, long-press menus, `rune-kit` components, headless runtime tests).
- Prerequisites: Rust Android targets, Android SDK, Android NDK; build via `rune android build` or the repo helper. Packaging modes trade `.so` compression/minification against direct mmap from the APK. `[V]`

**Platform integration already provided** `[V: ANDROID.md]`:
- Surface lifecycle across home/return and configuration changes; the live Rust runtime and app state are retained across Activity recreation.
- Safe area/cutout/insets, soft-keyboard inset, foldable display features; system Back routed as Escape through the runtime (closes modals first, otherwise leaves the Activity).
- IME/InputConnection with composition, selection handles, floating ActionMode toolbar, magnifier; TalkBack `AccessibilityNodeProvider` + touch exploration; haptics; clipboard (plain/HTML/images, sensitive flag).
- Credentials backed by a non-exportable **AndroidKeyStore AES-256-GCM key** + private SharedPreferences (`rune::credentials::Credentials::system()`), suitable for the device token. Auto Backup must exclude that prefs file (Keystore keys do not transfer). `[V]`
- Storage Access Framework document picker through `Tx::pick_file`/`pick_files`/`pick_save_file`; picked `content://` URIs become `FileHandle`s backed by a detached fd (streamed with `std::fs::File`, no cache copy). Path-based dialogs are refused on Android. `[V]`
- User-presence/biometric prompt (`Tx::request_user_presence`), incoming `ACTION_VIEW` URL routing (`App::on_open_url`), outgoing links, share intents helper, media playback (progressive/HLS), network-status `Cx::network_status()`/`on_network_change` (requires `ACCESS_NETWORK_STATE`). `[V]`
- Headless inspect socket on Android/iOS for tree/snapshot/input automation. `[V]`

**Not provided by Rune's Android host today** `[V/R]`:
- **No `native_view` embedding on Android.** `El::native_view`/`native_view_under` support macOS, iOS, Windows, Linux and web DOM only. An Android `WebView` (e.g. Readium) cannot be embedded under Rune UI through a supported API. Using Readium would force a Kotlin reader screen, breaking the "Rune UI" direction. `[V: docs/api-index.md; grep of native_view targets]`
- **No camera/barcode API.** There is no first-party CameraX/barcode bridge; a scanner needs a thin Kotlin Activity or a Rust camera stack (not present in Rune).
- **No first-party cross-target HTTP client.** The `fetch` example uses `web_sys` fetch on wasm and `rune::Latest` around native fetches; native networking is the app's Rust client (e.g. `reqwest` with rustls), web uses browser fetch. `[V: examples/fetch]`
- **No Android background-job/notification scheduler** (WorkManager/foreground service) documented in the host. Off-thread tasks live while the process lives; uploads/sync should be resumable and run while the app is active, with periodic background sync as a later Kotlin bridge if wanted.
- **No built-in file share-in (`ACTION_SEND`/`ACTION_VIEW` content URIs for ebooks).** Incoming links are URL-focused; receiving shared ebook files needs a small Kotlin intent bridge in the host/Activity extension (pass the fd/URI to Rust).
- **No EPUB, PDF, HTML/CSS book engine.** Rune is a UI framework; reading formats must be implemented in our Rust crates. `[V/I]`

**Sanguine reading:** Android can be a Rune-native app with a small, auditable Kotlin shell: Rune's stock host plus (a) a scanner Activity, (b) an intent bridge for shared/opened ebook files, and optionally (c) a PDF rasterizer bridge or background scheduler. All UI and app logic stays in Rust/Rune. `[I]`

---

## 3. Web target (for the admin console)

- **Experimental but usable target:** wasm32-unknown-unknown, rendered through **WebGPU** with a **WebGL2 fallback** (dual build via `--dual-gpu`); the runtime stays on the browser main thread and requests frames only while work is pending. `[V: WEB.md]`
- Single canvas marked `data-rune-canvas`; a CPU canvas can cover startup; static hosting only — no application server, Node.js runtime, SharedArrayBuffer, COOP/COEP headers required (serve `.wasm` as `application/wasm`; HTTPS off localhost). `[V]`
- **CSP:** pages must allow `script-src 'wasm-unsafe-eval'`; `bootRune()` validates Wasm feature support and can render a fallback for unsupported browsers. Baseline listed as Chrome/Edge 96+, Firefox 79+, Safari 15+ for core Wasm features, with WebGPU/WebGL2 required for rendering. `[V]`
- **HTTP:** browser `fetch` via `web_sys` (the `fetch` example shows the pattern). Cookies can be sent with `credentials: "include"`; same-origin admin avoids CORS. `[V: examples/fetch, WEB.md]`
- **Build:** Rune's web-build pipeline (`scripts/web-build.sh` in the Rune repo / CLI) emits `index.html`, loader JS and content-hashed wasm; `--dual-gpu`, `--split` lazy chunks, `--size-report`; the pinned `wasm-bindgen-cli` must match the locked `wasm-bindgen`. `[V: WEB.md]`
- **Assets/panels:** Rune web supports images, fonts/browser input, media, custom page mounting, and synchronous flush on `pagehide` for drafts; accessibility uses Rune's web accessibility mirror/ARIA roles. `[V]`

**Sanguine reading:** use Rune Web for the admin console as a static, same-origin wasm app served by the Rust server; no Node toolchain, no server-rendered templates. The web admin does **not** need the reader/PDF stack. Its login uses an HttpOnly server session cookie plus a CSRF token held in wasm memory; the device-token flow stays for Android. `[I/R: browser/GPU support, wasm size, keyboard/a11y QA]`

---

## 4. Capability matrix for Sanguine

| Need | Rune today | Sanguine plan |
|---|---|---|
| Shared UI across Android + web admin | Plain Rust views; per-target entry points; `rune-kit` | Shared `sanguine-ui` + theme/components; thin `sanguine-android` and `sanguine-web` entry crates |
| Android GPU UI, lifecycle, insets, Back, IME | First-party host | Use stock Rune Android host; vendor/adapt only for small extensions |
| Accessibility/TalkBack | Android `AccessibilityNodeProvider`; ARIA roles on web | Use roles/labels; validate with TalkBack and keyboard/screen-reader scripts (spike) |
| Token storage | Android Keystore-backed `Credentials`; web memory | Device token in Keystore-backed credentials; web admin session cookie + in-memory CSRF token |
| Pick/import ebooks | SAF document picker via `Tx::pick_file`, fd-backed `FileHandle` | Use directly; add thin Kotlin `ACTION_SEND`/`ACTION_VIEW` content-URI bridge |
| Share/open links | `open_url`, incoming `ACTION_VIEW` URL routing | Links use built-in; ebooks need intent bridge |
| Camera/barcode ISBN scan | None | Thin Kotlin `ScanActivity` (CameraX + ZXing), returns ISBNs to Rust; all queue/review UI in Rune |
| Reading reflowable EPUB | None | Build `sanguine-reader`: Rust EPUB parser + style subset + Rune text layout; canonical offsets attach to laid-out runs |
| PDF pages | None | `PageRasterizer` trait in Rust; spike Rust PDFium vs thin Kotlin `PdfRenderer` bridge; display page textures in Rune |
| Reflowable selection/highlights | Rune text selection/caret browsing primitives exist; book-wide highlight overlay is ours | Custom selection over `sanguine-reader` layout; spike S2 pass criteria |
| HTTP | Browser fetch on web; native client is app's choice | Shared `sanguine-api` DTO/client logic; transport: `reqwest` + rustls native, `web_sys` fetch on wasm |
| Local DB | App's choice (Rust) | `rusqlite` bundled on Android; no local DB on web admin |
| Background uploads/sync | In-process tasks; no WorkManager documented | Resumable in-app uploads/sync; optional thin Kotlin scheduler later |
| Headless visual verification | PNG snapshots, tree dumps, scripted input, inspect socket | Snapshot/golden tests for shared UI, admin and app screens; Android device tests for native bridges |

---

## 5. Risks and mitigations

| Risk | Evidence | Mitigation / gate |
|---|---|---|
| Rune is pre-release and moves quickly; breaking API changes | README/AGENTS: pin `dev` revs; fast history (8,655 commits by 2026-12-22; last local commit 2026-12-19) | Pin one `dev` rev in the workspace; bump in dedicated commits with a pin check, Android + wasm builds and snapshot re-baseline; no floating branches |
| Web target is experimental; GPU/browser variance; wasm size | WEB.md labels it experimental; WebGPU/WebGL2 required; CSP `wasm-unsafe-eval` | Dual WebGPU+WebGL2 build; test in target browsers; `--split`/size reports; static fallback page for unsupported browsers; admin is desktop-first |
| Android host lacks APIs Sanguine needs (camera, share-in ebooks, background jobs, PDF) | ANDROID.md/API index have no such first-party APIs; no Android `native_view` | Keep a thin, versioned Kotlin shell (`android/`): scanner Activity, intent bridge, optional rasterizer/scheduler; all UI in Rune; test on device |
| Custom EPUB renderer is a large scope | No book engine in Rune; HTML/CSS is broad | v1 scope: reflowable text-centric EPUB 2/3 with a documented CSS subset; FXL/CBZ later; spike S1 before M3; `sanguine-reader` isolated behind an engine trait |
| Reader selection/highlight UX in Rune | Selectable text/selection groups exist; cross-paragraph highlight overlay unproven | Spike S2 with pass criteria; custom layout/hit-testing fallback; v1 highlights limited to supported flow content |
| Rune UI cannot be ported to Blood directly today | Rune is Rust; Blood has no public compiler/Rune port | Share pure Rust logic (`sanguine-core`, text model, sync, reader layout) for a future Blood port; UI stays Rune/Rust; do not promise Blood UI port |
| Wasm admin auth/CSP mistakes | Tokens in browser storage are XSS-prone; CSP needs `wasm-unsafe-eval` | Same-origin admin served by Sanguine; HttpOnly SameSite=Strict session cookie; CSRF header from memory; strict CSP with no remote scripts; no device tokens in web storage |

---

## 6. Sources checked (2026-12-22)

- Local checkout `/home/luis/Projects/rune` at `b81dcab121caf9adcac62bccc5574069273ea5e2` (dev, 2026-12-19): `README.md`, `AGENTS.md`, `ANDROID.md`, `WEB.md`, `crates/rune/README.md`, `crates/rune-cli/README.md`, `docs/api-index.md`, `examples/README.md`, `examples/fetch/src/lib.rs`, `examples/android-hello/`, `examples/android-gallery/`, `crates/rune/src/platform/android/`, `crates/rune/android/`.
- Upstream: <https://github.com/anomalyco/rune> (branch `dev`), <https://github.com/anomalyco/rune/blob/dev/ANDROID.md>, <https://github.com/anomalyco/rune/blob/dev/WEB.md>, <https://github.com/anomalyco/rune/blob/dev/ARCHITECTURE.md>.
- Sanguine's prior reader survey (`docs/research/02-android-readers.md`) remains valid as an evaluation of Readium/app UX; Readium is no longer the chosen engine after the Rust + Rune direction.