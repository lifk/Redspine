# Redspine Reader Android — v0.2.0 product wiring + v0.3 EPUB reader results

**Date:** 2026-12-23  
**Package:** `packages/android` (nested workspace; excluded from the repository root workspace)  
**Compiler:** current pin Blood v0.0.23 (see M35 and M25 upgrade addenda); historical sections below record v0.0.19/v0.0.21/v0.2.0 M2–M20 runs.  
**Server:** `<tmp>/redspine-server` built from `packages/server`  
**Verdict:** **Wired and verified on an Android 15 emulator (API 35).** A real Blood
`ui.android` app pairs with the real Blood server using a single-use pairing code, saves and
reuses the Bearer token in app-private storage, fetches the real `/api/v1/works` catalog and
`/api/v1/sync/status`, handles refresh/forget/search/401/offline errors, survives relaunch and
landscape rotation, and passes all 56 automated runtime checks plus 13 native core tests.

**v0.3 addendum (same date):** the app now also opens real EPUB assets from the catalog,
renders paginated line-text pages in a Reader screen, resumes from server reading positions,
and syncs truthful dwell-gated reading evidence + positions through the durable outbox. The
pure core has **20 native tests** (13 existing + 7 new), `scripts/reader_runtime_test.py`
passes **47/47 checks** against the real server + emulator, and the legacy
`scripts/runtime_test.py` still passes **56/56 checks**. Details are in the final section.

## Phases 4–5 addendum — native media bridges and native UI retirement (2026-12-27)

- **Host bridge:** `android/java/dev/luis/redspine/app/RedspineActivity.java` (tiny `NativeActivity`
  subclass compiled to `classes.dex`, no Java UI) forwards SAF document/cover picker results,
  saves downloads to MediaStore `Downloads/Redspine` (API 29+) with app-external fallback, and
  opens the system share chooser with `ClipData` URI grant. Manifest uses `.RedspineActivity`
  and `hasCode="true"`; `build-apk.sh` runs `javac -source 8 -target 8` + `d8`.
- **Shared client/ABI:** `redspine_client` adds upload phase/progress/file/Cancel state, cover
  phase, download name/MIME/saved URI/Share action, mobile Read/Download/Share asset actions
  and audit/status fields; `abi.blood` implements a media state machine (document picker →
  chunked `POST/PUT/complete` upload with progress and cancel `DELETE /uploads/{id}`; cover
  picker upload; async import poll), download cache + MediaStore save + share, cover slot URL
  lifecycle, HTTPS extra headers/content-type, and shared-activity retry of queued native
  reading outbox ops.
- **Phase 5 cleanup:** removed native Catalog/Reading/Settings draw branches and superseded UI
  helpers; native `Screen` is `Pairing/Main/Reader`; retained only native pairing, EPUB/PDF
  reader, sync/outbox and platform bridges. Older emulator scripts gained shared-shell
  Library/work-detail entry, shared Refresh retry, shared Unpair and analysis polling (their
  pre-M28 native reader-chrome coordinates remain legacy outside the verified UX suite).
- **Tests:** full offline + Android gate **PASS=22 FAIL=0** (server **23/23**, shared client
  **56/56**, Android core **45/45**, live contract **78/78**, sync **84/84**, ingest **90/90**,
  acquire **31/31**, TLS **21/21**, backup **22**, Calibre **18**, Web real smoke OK); emulator
  `ux_runtime_test.py` **75/75** covering shared shell/reader, upload/cancel, cover upload,
  download/share chooser, metadata claims/locks, Options keys/toggles, two-step delete,
  acquisition selection/staged import, sync compact, device revoke and Unpair; evidence
  `evidence/ux/shots/01..35`, docs [M38](../../docs/measurements/M38-android-bridges-retirement.md).
- **Artifact:** signed arm64 debug APK versionCode **1082**, SHA-256
  `ef7fd6f69728439ba04cd7782a39ba9bcd86308e84fac2a44540443b526a0d98`.

## M28 UX review + immersive reader addendum (2026-12-24)

- Bottom navigation **Library / Reading / Settings**, pairing onboarding, 3-column cover-forward library with search/filter/sort chips, Reading overview/continue hero, Settings server version (from `/api/v1/healthz`) + app version + reader prefs.
- Reader is text-first/immersive by default (chrome hidden), infinite vertical scrolling default, tap text/page toggles header/progress/tools/panels; theme-aware Sepia/Light surfaces with dark status-bar strip; PDF page-first viewer with tap-to-toggle tools. Highlight markers use color styling without `[H]`/`[SEL]` prefixes.
- Pure core **40/40**; new `scripts/ux_runtime_test.py` **24/24** on API 35 with evidence in `evidence/ux/`; older runtime scripts retain pre-M28 tap coordinates. See [docs/measurements/M28-android-ux-review-settings-version.md](../../docs/measurements/M28-android-ux-review-settings-version.md).

---

---

## v0.0.23 upgrade addendum (2026-12-25)

- Compiler pin, all package locks and vendored `host/pkg/ui/**` refreshed to Blood v0.0.23; local fling, WindowHost adopt stubs and JNI VM hook re-applied on upstream `native_activity.c`.
- Archived `adonm/blood-html` replaced by vendored `adonm/blood-web` v0.11.0 `pkg/html` (package 0.9.0) as workspace package `packages/android/vendor/blood_html`; core DOM adapter and entity regression test updated. (M70 later removed the vendored copy and switched to first-party `pkg/html.parse`.)
- Repository root workspace now includes Android packages so external `pkg add github:lifk/Redspine@<sha> --path packages/android` resolves `redspine_android_core` (Blood Bank installability); `scripts/package_smoke.py` added.
- Core tests **42/42**; signed debug APK built (`versionCode 1070`). See [docs/measurements/M35-blood-0.0.23-upgrade.md](../../docs/measurements/M35-blood-0.0.23-upgrade.md).

---

## v0.0.21 upgrade addendum (2026-12-24)

- Vendored `host/pkg/ui/**` refreshed to Blood v0.0.21: upstream image store/Vulkan image lane replaces the temporary custom `vulkan_image_*` pass; printable keys/IME/Back/text fixes come from upstream; Redspine keeps only the bridge export rename, WindowHost adopt stubs and JNI VM hook.
- Added pure-Blood `adonm/blood-html` v0.3.0 for tolerant XHTML parsing (EPUB chapters/nav); core engine namespaces moved under `redspine_android_core.*`.
- Core tests **33/33** (v0.0.21); signed debug APK **5,935,604 B**; emulator PDF runtime **47/47** on API 35 with the upstream image pass (zoom 125/150%, pan, TOC/search, resume). Base/EPUB reader emulator scripts still carry pre-M23 tap coordinates and were not rerun in this pass. See [docs/measurements/M25-blood-0.0.21-upgrade.md](../../docs/measurements/M25-blood-0.0.21-upgrade.md).

---

## 1. What was built

| Path | Purpose |
|---|---|
| `package.blood`, `workspace.blood`, `package.lock` | Root `redspine_android` cdylib package + nested workspace (`.`, `core`; `vendor/blood_html` removed in M70). Links copied C23 host sources; since v0.0.23 the repository root workspace also lists the Android packages so external `pkg add --path packages/android` resolves workspace siblings (Blood Bank installability). |
| `core/` (`redspine_android_core`) | Pure Blood UI/model package: screen states, `want_pair`/`want_refresh`/`want_status`/`want_forget` command state, URL validation, pairing-code normalization, JSON DTOs/parsers, HTTP response parser, config/status codecs, snapshot codec, `ui.App<Msg>` screens, and 13 native tests. No network or filesystem I/O. |
| `abi.blood` | `AndroidApp.h` ABI exports (`ANativeActivity_onCreate`, `blood_android_open/close/event/snapshot`), app-private config/status file I/O via `std.sys.Fs`, plain HTTP/1.1 client over `std.sys.Net` TCP, and execution of the core's `want_*` commands. |
| `host/` | Verbatim v0.0.19 Android host C23/Vulkan/JNI sources (same as S4) plus a minimal in-package change: `bridge.c` entry rename to `blood_redspine_activity_entry` / `blood_redspine_native_activity_on_create`, and a printable-key helper in `native_activity.c` mapping US-layout printable Android key codes (A–Z, 0–9, space, punctuation, shifted pairs) to `BLOOD_ANDROID_EV_TEXT`. No files outside `packages/android` were changed. |
| `android/AndroidManifest.xml`, `android/res/values/strings.xml` | `dev.luis.redspine.app`, label `Redspine Reader`, versionName 0.2.0 with monotonic commit-count versionCode (see M33), `hasCode=false`, `debuggable=true` (debug build), `INTERNET`, `usesCleartextTraffic=true` (dev-only), `extractNativeLibs=true`, NativeActivity launch. |
| `build-apk.sh`, `run-tests.sh`, `tools/clang-gnu` | Reproducible cdylib/APK build+sign+verify, pure core checks/tests, and host-test clang wrapper (same as S4). |
| `scripts/runtime_test.py` | Automated real-server + emulator end-to-end test: setup, fixtures, install, config/auto-pair, screenshots, DB/token-hash assertions, refresh/relaunch/landscape/search/forget/manual-pair/401/recovery, memory/logcat; tears down server and stops the emulator. |
| `artifacts/` | `redspine-android-debug.apk`, `apk-verify.txt`, `apk-badging.txt`, `apk-contents.txt`, `SHA256SUMS`, `build.log`, `tests.txt`, `core-check.txt`. |
| `evidence/` | `runtime-test.txt`, `screenshots/01..10*.png`, `status-*.txt`, `crash.log`, `app-logcat.txt`, `meminfo.txt`, `server.log`. |

---

## 2. Architecture and boundaries

### Pure core (`core/app.blood`, testable natively)

- **Screen states:** `Pairing` (defaults `http://127.0.0.1:8080`, empty code, `Android Reader`,
  pairing code normalized to uppercase with hyphens/whitespace stripped) and `Catalog` (server
  URL, book cards with title/authors, Refresh, Forget device, sync status line
  `Sync seq N · catalog M · epoch <short>`, offline/error states, search filter over loaded
  books).
- **Network command state:** `want_pair`, `want_refresh`, `want_status`, `want_forget`, plus
  `loading`, `error`, `bootstrapped`. Pure `update()` transitions raise/enqueue commands and
  apply typed results (`PairSucceeded`, `CatalogLoaded`, `StatusLoaded`, `AuthLost`, ...).
- **Validation/parsing:** strict `http://host:port` (IPv4 dotted quad or lowercase `localhost`,
  port 1..65535, no path/query/fragment/userinfo/whitespace/leading-zero port); pairing-code
  normalization/validation; `std.json` DTOs for pair request/response, `CatalogPage`/books and
  `SyncStatus`; HTTP status/header/body framing (including Content-Length and problem+json
  `detail` extraction); config key=value codec; status summary; length-prefixed snapshot codec
  that deliberately omits the token and books.
- **Errors:** URL/code validation messages, pairing 401 message with server problem detail,
  non-2xx mapping, auth-loss transition (clears token/code/books, returns to Pairing), offline
  status line, wrapped multi-line error/help text.
- **Tests:** 13 native tests in `core/app_tests.blood` cover URL validation (valid and 20+
  rejection cases), code normalization, pair request/response JSON, catalog/status JSON, HTTP
  framing last-header Content-Length regression, problem details, state transitions and errors,
  config/startup application, token-free status summary, snapshot roundtrip/junk, wrapped text,
  host-free draw declarations for both screens, and `ui.android.Surface` request packing/routing.

### ABI layer (`abi.blood`)

- Exports the same C ABI as S4; snapshots use the same `ui.android.Surface<Msg>` / handle store.
- **HTTP/1.1 client** over `std.sys.Net` TCP with `provide { ui.WindowHost, std.sys.Net.Live,
  std.sys.Clock.Live, std.sys.SystemFs }`: parses `http://IP:port` or `localhost`, connects with a
  5 s connect deadline, sends `Connection: close` + optional `Authorization: Bearer <token>` and
  JSON body, reads to EOF, and parses with the core HTTP response parser. Plain HTTP only.
- **Startup/first event** (`bootstrap`): creates files dir, loads `files/redspine.conf`, and
  applies it. If a token exists it skips pairing and queues catalog + status refresh. If there is
  no token but a valid URL + code, it auto-pairs once. If neither, Pairing is shown with defaults.
- **Command execution** (`process_pending`): `want_pair` POSTs `/api/v1/auth/pair` with
  `{code, device:{name, platform:"android", app_version:"0.2.0"}}`, saves token/device_id on
  success; `want_refresh` GETs `/api/v1/works?q=&limit=200` with Bearer; `want_status` GETs
  `/api/v1/sync/status` with Bearer; `want_forget` removes the config file; 401 clears stored
  auth and returns to Pairing without retrying the dead token. Results are applied outside
  `App.on`, so the scene is explicitly invalidated before the post-network frame so the new
  screen is presented (first frame shows the loading state).
- **Files:** `/data/user/0/dev.luis.redspine.app/files/redspine.conf` (key=value:
  `server_url`, `pair_code`, `device_name`, `token`, `device_id`) and
  `/data/user/0/dev.luis.redspine.app/files/status.txt` (assertion summary:
  `state`, `screen`, `loading`, `books`, `visible`, `sync_valid`, `sync_seq`,
  `catalog_seq`, `epoch`, `server_time`, `server_hlc`, `device_id`, `server_url`,
  `query`, `error`, `titles`). The token is never written to `status.txt` or logs.

### Host C

Stock v0.0.19 C23/Vulkan/JNI host copied from `spikes/s4-android/host/pkg/ui`. Only package-local
changes:

1. `host/bridge.c` exposes `blood_redspine_activity_entry`, paired with
   `-DANativeActivity_onCreate=blood_redspine_native_activity_on_create` in `package.blood`.
2. `native_activity.c` adds `blood_android_printable_char()` and dispatches printable key events
   as `BLOOD_ANDROID_EV_TEXT` in `blood_android_handle_key`. This makes hardware keyboards and
   `adb shell input text` edit fields (proven by typing the server URL incl. `:` and `/`, the
   pairing code, and the catalog search query). The stock soft-IME input connection is still not
   implemented.

### Security boundary (explicit)

- **No TLS on Android yet.** The app speaks plain HTTP/1.1 only; `usesCleartextTraffic="true"` is
  a debug/development concession. Use it only with `adb reverse tcp:PORT tcp:PORT` to a loopback
  server or on a trusted local network. Do not send real credentials or tokens over untrusted
  networks; an Android platform TLS / OpenSSL bridge is required before network exposure.
- **Token at rest:** the Bearer token is stored **in plaintext** in the app-private
  `files/redspine.conf` (mode 0600 via `write_text`/umask, inside the app's private data dir).
  Android Keystore encryption is not wired yet. The app never logs the token; the server stores
  only SHA-256 `token_hash` (verified by runtime test). Debug builds set `android:debuggable="true"`
  so `run-as` can read/write config/status during automated testing; remove for release.
- **Config/status files** are app-private and used for pairing automation and runtime assertions.

---

## 3. API calls used

| Step | Request | Notes |
|---|---|---|
| Pair | `POST /api/v1/auth/pair` `{code, device:{name:"Android Reader", platform:"android", app_version:"0.2.0"}}` | Code normalized uppercase; server marks single-use; response token `sng_<64 hex>`, `device_id`, `user`. |
| Catalog | `GET /api/v1/works?q=&limit=200` with `Authorization: Bearer <token>` | Real `{items:[{id,title,authors,revision}], next_cursor}`; rendered title + joined authors. Filtering is client-side over loaded books. |
| Sync status | `GET /api/v1/sync/status` with Bearer | Real `personal_seq`, `catalog_seq`, `log_epoch`, `server_time`, `server_hlc`; UI shows `Sync seq N · catalog M · epoch <first 8 of log_epoch>`. |
| Refresh | Catalog + sync status requests again | Picks up server-side catalog changes. |
| Relaunch | No `/auth/pair` call when token exists | Catalog + sync status only; no new device row. |

No reader/content, sync-ops, device-list or revocation calls are implemented in the app yet.

---

## 4. Build and pure verification

```sh
cd <repo>/packages/android
export PATH=<blood-bin>:$PATH
./run-tests.sh        # core check+test, then root package check
./build-apk.sh        # cdylib + aapt2 + zipalign + apksigner + evidence
```

Observed (`artifacts/tests.txt`):

```text
ok: check
ok listed=0 picked=13 executed=3 passed=13 failed=0 skipped=0 refused=0 cached=10
ok: check
```

Repository root `blood check` remains `ok: check` (Android package is in its own nested workspace
at `packages/android/workspace.blood`).

Build output:

- `artifacts/redspine-android-debug.apk`: **1,397,164 bytes (1.4 MiB)**, SHA-256
  `af89bb90c2cba5ad6b28a91e0c14fa10d3dc4464a5539bd3cb67968bdacb4bad`
- `apksigner verify`: **Verifies**, APK Signature Scheme **v3** true (v1/v2/v4 false), 1 signer,
  RSA 2048, DN `CN=Redspine Reader, O=Redspine, C=US`.
- `aapt2 dump badging`: package `dev.luis.redspine.app`, versionCode 2, versionName 0.2.0,
  minSdk 28, targetSdk 35, label `Redspine Reader`, launchable-activity
  `android.app.NativeActivity`, native-code `arm64-v8a`, INTERNET permission, debuggable.
- APK contents: `AndroidManifest.xml`, `resources.arsc`,
  `lib/arm64-v8a/libredspine_android.so` (1,373,616 B, stored at 16,384 alignment),
  `META-INF/REDSPINE.{SF,RSA}`, `META-INF/MANIFEST.MF`. **No `classes.dex`** (zero Java code).
- `zipalign -c -P 16 -v 4`: **Verification successful** (16 KiB page alignment).
- Host C is compiled by `blood build` with `-std=c23 -Wall -Wextra -Werror` via NDK 29.0.14206865.

---

## 5. Runtime verification on Android 15 emulator

Environment: AVD `redspine35x` (system-images;android-35;google_apis_playstore;x86_64), Android
15, `abi-list=x86_64,arm64-v8a`, 1080x2400 @ 420dpi, emulator headless with SwiftShader and KVM;
arm64-v8a APK runs under ARM64 translation. Server: real `<tmp>/redspine-server` on
`127.0.0.1:18090` with temp DB `<tmp>/redspine-android-rt/redspine.db`, paired with
`adb reverse tcp:18090 tcp:18090`.

```sh
cd <repo>/packages/android
python3 scripts/runtime_test.py
```

Result: **`SUMMARY: 56/56 checks passed, 0 failed`** (full transcript
`evidence/runtime-test.txt`; the script starts the emulator/server if needed and stops both at
the end). Key evidence:

- **Install/launch:** `adb install -r` Success; cold launch/auto-pair **1205 ms**; relaunch with
  saved token **442 ms**.
- **Auto-pair from config:** config with `server_url=http://127.0.0.1:18090` + single-use code
  (no token) auto-paired on first event, saved `token=sng_…` (68 chars) and `device_id`, then
  rendered Catalog with both real server titles: `titles=Piranesi; The Left Hand of Darkness`.
- **Sync status:** status file `sync_valid=1 sync_seq=0 catalog_seq=2 epoch=01a2a009`; a direct
  Bearer call to `/api/v1/sync/status` matched app epoch short value, `personal_seq=0`,
  `catalog_seq=2`, and app stored server_time/server_hlc.
- **DB/token security:** exactly **1** `devices` row with `name=Android Reader`,
  `platform=android`, `app_version=0.2.0`; `token_hash` equals `sha256(token)` hex (64 chars),
  token plaintext absent from DB; pairing code row has `used_at` set. No token in
  `status.txt`, logcat, or server log.
- **Refresh:** added `Kindred` / `Octavia E. Butler` via API after launch, tapped Refresh; status
  updated to `books=3`, `titles=Kindred; Piranesi; The Left Hand of Darkness`, sync
  `catalog_seq=3`; devices still 1 row.
- **Relaunch:** force-stop + launch skipped pairing (token unchanged, device_id unchanged, devices
  still 1 row, pairing code still used once), loaded 3 books.
- **Rotation:** landscape screenshot 2400x1080 reflows layout, state retained, process alive.
- **Search:** typed `kindred` via printable-key bridge; `1 of 3 books match "kindred"`; clearing
  restored 3 visible books.
- **Forget device:** removed `files/redspine.conf`, cleared books/state, returned to Pairing.
- **Manual Pair button:** cleared/retyped the server URL (including `:` and `/`) and pairing
  code (entered lowercase, normalized uppercase) through the UI fields, tapped Pair; app paired
  (new device row, hash matches new token) and loaded 3 books.
- **401 re-pair error:** relaunched with an already-used pairing code; app showed wrapped
  `Pairing failed (401): invalid, used or expired pairing code`, stayed in Pairing, saved no
  token, process alive, no crash. Recovered with a fresh code (3rd expected device row, all
  token hashes match their tokens).
- **Crash/memory:** `logcat -b crash` empty; no `FATAL EXCEPTION`/`AndroidRuntime`; app logcat
  has no tokens. `dumpsys meminfo`: **TOTAL PSS 66,433 kB**, **TOTAL RSS 168,076 kB**,
  Native Heap ~12.1 MB.
- **Screenshots inspected visually:** `evidence/screenshots/01-catalog-auto-pair.png`,
  `02-catalog-refresh-three-books.png`, `03-catalog-relaunch.png`, `04-landscape.png`,
  `05-search-filter.png`, `06-pairing-after-forget.png`, `07-pairing-manual-entry.png`,
  `08-catalog-after-manual-pair.png`, `09-pairing-error-401.png`, `10-catalog-recovered.png`.
  They show real server titles/authors (not mock data), real sync line with server epoch, and
  the 401 error banner.
- Emulator stopped at end of the run (`adb emu kill`).

---

## 6. Verified vs not verified

**Verified**

- Pure core: 13 native tests pass; root package check passes; repository root check unaffected.
- APK build/sign/align/contents: v3 signature, 16 KiB alignment, arm64-v8a, no classes.dex.
- Real server + emulator end-to-end: config auto-pair, manual UI pairing, real catalog fetch,
  real sync status fetch, token persistence across process restart, server-side single device
  row/token hash check, refresh after server add, Forget, 401 error and recovery, search filter,
  printable-key bridge, landscape rotation, crash-free logcat, memory snapshot.

**Not verified / known gaps**

- **No physical arm64 device**; emulator uses ARM64 translation on x86_64 SwiftShader, not a
  physical arm64 GPU driver or performance profile.
- **No TLS on Android** (plain HTTP only; cleartext traffic enabled for dev). TLS requires a
  future platform TLS/OpenSSL bridge; no certificate pinning or QR scanning yet.
- **Soft keyboard IME still unimplemented** in the stock host (`showSoftInput` fails because the
  input view is not served / no JNI InputConnection). Fields work via hardware keys and our
  printable-key bridge (including `adb shell input text`), but a touch-only user without a
  hardware keyboard cannot type yet. Keys outside the mapped US printable set and non-ASCII IME
  composition are not delivered.
- **Token at rest is plaintext** in app-private `files/redspine.conf`; Keystore encryption is not
  built. Debug build is `debuggable=true` for `run-as` automation.
- **No reader/content view, no sync-ops push/pull, no device revocation** from the app; Forget
  only clears local state (server device row remains). Catalog uses `limit=200` and ignores
  `next_cursor`; no pagination/incremental sync yet.
- **Blocking network on UI thread** with 5 s connect timeout; a stalled read can block longer
  (no read timeout/poll loop), and the loading frame is shown before the request but there is no
  spinner animation. No offline cache beyond in-memory state; relaunch always needs the server.
- **Host limitations inherited from S4:** no accessibility tree/TalkBack, Back key goes to
  launcher, no insets injection (layout uses fixed top padding), no clipboard/share/camera/SAF/
  background bridges, no Android frame-time profile.
- Config/status file paths are hardcoded to `dev.luis.redspine.app`; changing applicationId
  requires updating `FILES_DIR`/`CONFIG_PATH`/`STATUS_PATH` in `core/app.blood`.

---

## Independent parent re-run (2026-12-23)

Re-ran `python3 packages/android/scripts/runtime_test.py` against the freshly built `<tmp>/redspine-server` (which includes the new sync + metadata routes): exit 0, `SUMMARY: 56/56 checks passed, 0 failed`; evidence refreshed under `evidence/`. Also re-ran `./run-tests.sh`: 13/13 tests pass.
---

# v0.3.0 extension — EPUB reader and reading-progress sync (2026-12-23)

**Verdict:** **Implemented and runtime-verified on the Android 15 emulator against the real
`<tmp>/redspine-server`.** A real EPUB uploaded through the server's upload/import/approve
pipeline downloads to app-private cache, is parsed and paginated purely in Blood, renders page
text, syncs dwell-gated `read.evidence` + `position.update`, resumes at the server's highest-seq
position, persists an offline outbox, and retries/clears it on Refresh. All 20 core tests, 47/47
reader runtime checks and 56/56 existing runtime checks pass.

## 1. New / changed files

| Path | Purpose |
|---|---|
| `core/epub.blood`, `core/dom.blood`, `core/text.blood`, `core/flow.blood`, `core/layout.blood`, `core/ranges.blood` | Copied verbatim from `spikes/s1-s2-reader/src` (namespaces `spike_reader.*`): ZIP/OPF/spine/XHTML parser, `epub_text_v1` text model, flow tree, grapheme layout/pagination and range algebra. |
| `core/package.blood`, root `package.lock` | `redspine_android_core` now also depends on Blood `xml` and `zip`; `blood pkg lock` locked both (plus existing ui deps) in the nested workspace root lock. |
| `core/reader.blood` | Pure reader model (`redspine_android_core.reader`): flat `ReaderBook`/`ReaderPage` list (flow index, page index, canonical ranges via `layout.page_ranges_global`, page lines from glyphs + image placeholder, progression), `page_for_offset`, `best_position`, HLC/UUIDv7 builders, compact `position.update`/`read.evidence` JSON op builders, outbox line codec and push-body builder. |
| `core/fixtures/mini.epub`, `core/fixtures/medium.epub` | `mini.epub` copied from the spike (The Quiet River, 704 code points, 4 spine items); `medium.epub` is a generated 2-flow EPUB (~4.5k code points) used to prove multi-page flow flattening. |
| `core/app.blood` | Added `Screen.Reader`, `Msg.OpenBook/BackToCatalog/NextPage/PrevPage/ReaderLoaded/ReaderFailed/SyncPushed/SyncFailed`, work-detail/reading/push DTOs + parsers, EPUB selection, resume resolver, dwell/evidence + position enqueue, outbox pruning, Reader screen UI (Library, title/authors, Sync line, Page N of M + %, covered, line text boxes, Prev/Next), catalog **Read** button and extended assertion fields in `files/status.txt`. |
| `core/reader_tests.blood` | 7 new native tests: mini.epub pagination/ranges/lines, resume highest-seq page selection, dwell rule (short vs ≥2 s), leave-reader evidence, outbox codec/push body/response clearing+rejection, JSON DTO parsing/work-detail selection/reader draw, and generated medium.epub multi-page coverage. |
| `abi.blood` | App-private outbox load/save/remove (`files/outbox.txt`) and EPUB cache (`files/books/<asset_id>.epub`); `do_open_book` (work detail → ready EPUB → cached/downloaded bytes → parse/paginate → `/reading` resume → ReaderLoaded/Failed); `do_sync_ops` (fresh `/sync/status`, batch POST `/sync/ops`, 409 epoch refetch + one retry, response pruning); event-time `now_ns` injection for dwell; pending loop handles `want_open_book` and `want_sync`. |
| `scripts/reader_runtime_test.py` | New end-to-end test: upload `mini.epub` via `/uploads` chunk+complete, PATCH authors `["Ursula K. Le Guin"]`, approve new work, pair app, open reader, verify pages/evidence/position/resume/prev-short-dwell/offline outbox retry, screenshots and token/log/DB checks. Uses port 18091 and `evidence/reader/`. |
| `evidence/reader/` | `reader-runtime-test.txt` (47 checks), status/`reading-*.json`/sync JSON snapshots, `crash.log`, `app-logcat.txt`, `server.log`, and `shots/01..07*.png`. |

## 2. Reader architecture

- **Pagination (pure, native-testable):** `reader.reader_layout()` is the deterministic
  `LayoutConfig` (360×520 viewport, 16 margin, 16 px font, 1400 milli line height, 500 milli
  paragraph gap, 24 list indent). For each spine flow, `layout.lay_out(flow, cfg)` is run once
  at open; every page is flattened into a `ReaderPage` carrying `flow_index`, `page_index`,
  `ranges = layout.page_ranges_global(layout, page, cumulative_base)`, `global_start/end`,
  `progression_milli = global_start * 1000 / coord_total`, and display `lines` rebuilt from
  glyph slices (`[image: alt]` placeholder for image-only pages). `mini.epub` yields 4 pages:
  ranges `[0,302)`, `[302,537)`, `[537,538)` (plate), `[538,704)`; the generated
  `medium.epub` splits its first flow across ≥5 pages and retains exact canonical coverage.
- **Open flow:** catalog card **Read** → `Msg.OpenBook(work_id)` sets `screen=reader` loading
  state and queues `want_open_book`; ABI does `GET /api/v1/works/{id}` (Bearer), picks the
  first `state=="ready"` asset with `format=="epub"` or `media_type=="application/epub+zip"`,
  downloads via `GET /api/v1/assets/{asset_id}/file` (Bearer) or reuses app-private
  `files/books/<asset_id>.epub`, parses with `spike_reader.epub.open_epub`, paginates, then
  gets `GET /api/v1/works/{id}/reading` (Bearer) and resolves the highest-`seq` position for
  the asset to a page via `page_for_offset` (containing offset, else nearest page start).
  PDF-only/missing assets and EPUB parse failures produce a clear Reader error state with a
  Library back button; 401 follows the existing auth-loss path to Pairing.
- **Reader UI:** global header + `Library` button, book title/authors, `Sync seq N · catalog M ·
  epoch` line with pending/offline suffix, `Page N of M · P% · covered C/T` when available,
  page lines as text boxes in a scroll, and bottom `Prev`/`Next` buttons (disabled at ends).
- **Truthful progress sync:** the host injects the event `now_ns`; `ReaderLoaded` sets
  `page_shown_ns`. On `NextPage`/`PrevPage` the dwell is `now_ns - page_shown_ns`; only when
  `dwell >= 2_000_000_000 ns` is `read.evidence` enqueued for the page being left, with its
  canonical global ranges, `source:"page_view"`, a session id and layout fingerprint.
  `position.update` (kind `epub_flow`, 1-based page, global_offset=page start,
  progression_milli/progression, total_progression=1000) is always enqueued for the new page
  with reason `page_turn`; opening emits `open` or `jump` when resuming. `BackToCatalog`
  applies the same ≥2 s dwell rule to the visible page and leaves without a new position op.
  Op ids are UUIDv7 derived from wall ms + op counter + device id; HLCs are
  `<ms>-<4hex counter>-<device_id first 8 hex>` with wall clock `now_ns / 1_000_000`.
- **Outbox + sync:** enqueued ops append to in-memory outbox marked dirty and are persisted as
  `<op_id>\t<compact op JSON>\n` lines in `files/outbox.txt`. `want_sync` triggers
  `GET /api/v1/sync/status` for the current `log_epoch`, then
  `POST /api/v1/sync/ops` `{device_id, log_epoch, ops}`; a 409 refetches status and retries
  once. On 200, accepted/duplicate/rejected op ids all clear from outbox (rejection summary and
  code recorded in `last_sync_result`, never crashing); server_seq updates `Sync seq`.
  Offline sync failures set `sync_error`/`sync_offline` and keep pending ops, retried on
  startup (`bootstrap` loads outbox), Refresh, or the next open/turn. `status.txt` exposes
  `reader_loaded`, `reader_loading`, `reader_page`, `reader_page_count`, range start/end,
  progression, covered, resumed, excerpt, reader_error, outbox count, sync_error/offline and
  last_sync_result; the token is never written to status/outbox/logs.

## 3. Endpoints used by the app and test

| Endpoint | Use |
|---|---|
| `POST /api/v1/auth/pair`, `GET /api/v1/works?q=&limit=200`, `GET /api/v1/sync/status` | Existing pairing, catalog and sync display unchanged. |
| `GET /api/v1/works/{id}` (Bearer) | Work detail with editions/copies/assets; choose first ready EPUB. |
| `GET /api/v1/assets/{asset_id}/file` (Bearer) | Download raw EPUB bytes (cached under `files/books/<asset_id>.epub`). |
| `GET /api/v1/works/{id}/reading` (Bearer) | Highest-seq position for resume, server `covered_units`/ranges for display. |
| `POST /api/v1/sync/ops` (Bearer) | Push batched outbox `position.update` / `read.evidence` ops; 409 epoch mismatch refetch+retry once. |
| Test-only: `POST /api/v1/setup`, `POST /api/v1/auth/web-login`, `POST /api/v1/devices/pairing-codes`, `POST /api/v1/uploads`, `PUT /api/v1/uploads/{id}`, `POST /api/v1/uploads/{id}/complete`, `PATCH /api/v1/imports/{id}`, `POST /api/v1/imports/{id}/approve` | Real server fixture setup: upload `mini.epub`, patch authors to `Ursula K. Le Guin`, approve as new work. |

## 4. Exact commands and observed outputs

```sh
cd <repo>/packages/android
export PATH=<blood-bin>:$PATH
./run-tests.sh
```

`artifacts/tests.txt`:

```text
ok: check
ok listed=0 picked=20 executed=8 passed=20 failed=0 skipped=0 refused=0 cached=12
ok: check
```

```sh
./build-apk.sh
python3 scripts/reader_runtime_test.py
python3 scripts/runtime_test.py
```

Observed build: `ok: built redspine_android -> build/libredspine_android.so`; APK
`artifacts/redspine-android-debug.apk` **1,864,108 bytes (1.8 MiB)**, SHA-256
`1e17a8d6421a7405b82c9bca7b7fe2806586b5bde9e7df7572a59e0861ab34e8`, v3 signed, 16 KiB aligned,
arm64-v8a, **no classes.dex**, package `dev.luis.redspine.app` versionCode 2 / versionName 0.2.0.

`evidence/reader/reader-runtime-test.txt` excerpt:

```text
uploaded mini.epub (3076 bytes sha256 d8e7bb5f65af…) -> import 01a2a1ea-ac78-7c46-802a-f4ef3ba08c25 state=needs_review
approved import -> work 01a2a1ea-ac7d-7aca-afab-ba9e78df1680 asset 01a2a1ea-ac7d-7d5f-81b3-1d80ee6d1142
...
[PASS] EPUB cached app-privately under files/books/<asset>.epub — -rw------- ... 3076 ... 01a2a1ea-ac7d-7d5f-81b3-1d80ee6d1142.epub
[PASS] reader paginated mini.epub into 4 pages — 4
[PASS] reader starts on page 1 of 4 — page=1 range=0..302
[PASS] Next advances to page 2 range 302..537 — page=2 range=302..537
[PASS] server evidence ranges match page 1 canonical range — ranges=[{'start': 0, 'end': 302}]
[PASS] server covered_units == 302 after 2s dwell on page 1 — covered=302
[PASS] server position advanced to page 2 with locator global_offset/progression — page=2 offset=302 prog=428 reason=page_turn
[PASS] server personal_seq increased after page turn sync — 1 -> 3
[PASS] Prev syncs new position page 1 (short dwell) — page=1 offset=0 reason=page_turn seq=4
[PASS] short dwell adds NO evidence range/covered units — covered=302 ranges=[{'start': 0, 'end': 302}]
[PASS] Prev position increased position seq / personal_seq — pos_seq=3->4 personal=3->4
[PASS] reopen resumes at server-saved page 2 offset 302 — page=2 resumed=1 range=302..537
[PASS] resume emits position.update reason jump at saved page 2 — page=2 offset=302 reason=jump
[PASS] offline page turn keeps reader responsive and queues ops — outbox=2 sync_error=Sync offline: Connection failed: Connection refused
[PASS] outbox persisted to app-private files/outbox.txt — lines=2
[PASS] Refresh retries and clears pending outbox — outbox=0 sync_error=
[PASS] retried evidence covers page 1+2 [0,537) with 537 units — covered=537 ranges=[{'start': 0, 'end': 537}]
[PASS] offline page 3 position flushed after retry — latest page=3 offset=537 seq=8
[PASS] logcat crash buffer empty
[PASS] no token in app logcat / status.txt / evidence text files
[PASS] relaunch reused device token (no duplicate device row) — rows=1
[PASS] server stores token hash only
[PASS] server log contains no bearer token
...
SUMMARY: 47/47 checks passed, 0 failed
```

Server reading snapshots (`evidence/reader/*.json`):

- after open: position `page=1, global_offset=0, reason=open, seq=1`; covered 0.
- after ≥2 s dwell + Next: `covered_units=302`, `ranges=[{start:0,end:302}]`, frontier 302,
  position `page=2, global_offset=302, progression_milli=428, reason=page_turn, seq=3`,
  `personal_seq 1 -> 3`.
- after short-dwell Prev: covered/ranges unchanged, position `page=1, global_offset=0, seq=4`.
- after relaunch + reopen: reader `page=2, reader_resumed=1, covered=302/704`, position
  `reason=jump`.
- offline Next then Refresh retry: final `covered_units=537`, `ranges=[{start:0,end:537}]`,
  frontier 537, position `page=3, global_offset=537, seq=8`, outbox 0.

Legacy suite re-run: `SUMMARY: 56/56 checks passed, 0 failed` (freshly built APK; 1 device row
for initial flow, no crashes, no token in logs/status/server log). Emulator stopped at end of
both scripts.

## 5. Screenshots (in `evidence/reader/shots/`, visually inspected)

| Screenshot | Observed content |
|---|---|
| `01-catalog-quiet-river.png` | Catalog shows only **The Quiet River / Ursula K. Le Guin** with a full-width red **Read** button; sync line and 1 book. |
| `02-reader-page1.png` | Reader header: Library, The Quiet River, Ursula K. Le Guin; `Sync seq 1 · catalog 1 · epoch …`; `Page 1 of 4 · 0%`; page text “The Quiet River”, “The quiet river runs past the old mill…”, “It was a bright cold day in April…”, CJK text and café/café; Prev (disabled) / Next. |
| `03-reader-page2.png` | `Sync seq 3 …`, `Page 2 of 4 · 42%`; page 2 text “Maps and Marks”, “Before the bridge…”, “Repeated phrases: the quiet river is here…”, footnote and `[image: A small plate]`. |
| `04-reader-page1-after-prev.png` | Page 1 again after short-dwell Prev; sync seq 4; covered still not shown (302 on server, no evidence added). |
| `05-catalog-after-back.png` | Library back to catalog with Read button. |
| `06-reader-resumed-page2.png` | Relaunch + reopen: `Page 2 of 4 · 42% · covered 302/704`, same page 2 text. |
| `07-reader-offline-page3.png` | Offline page turn: sync line reads `… · offline · 2 pending`, `Page 3 of 4 · 76% · covered 302/704`, image-only page shows `[image: A plate]`, bottom Prev/Next. |

## 6. Verified vs limitations

**Verified**

- 20 native core tests pass (13 existing + 7 new: reader pagination/ranges/lines/resume/dwell/
  outbox/DTO/generated medium EPUB); root package check passes.
- Fresh APK builds/signs v3 with 16 KiB alignment, arm64-v8a, no `classes.dex`; APK size/hash above.
- Real server + emulator: upload/import/approve of `mini.epub` with authors PATCH; auto-pair;
  catalog displays The Quiet River; Read downloads/caches EPUB and paginates to 4 pages;
  screenshot text visually verified; page turns with dwell ≥2 s produce server evidence matching
  canonical page ranges and increase `personal_seq`; short-dwell Prev emits a new position but
  no evidence; relaunch + reopen resumes at saved page 2 with `reason=jump`; offline turn keeps
  reader responsive, persists 2-op outbox, and Refresh after reconnect flushes it (covered 537,
  ranges `[0,537)`, position page 3 offset 537); crash buffer empty, no token in logs/status/
  evidence/server log, single device row/token hash only on relaunch.
- Legacy `scripts/runtime_test.py`: 56/56 still pass (pairing/catalog/status/refresh/relaunch/
  rotation/search/forget/manual-pair/401+recovery preserved).

**Limitations / not verified (honest)**

- **EPUB reflowable reader only.** PDF (and non-EPUB) assets are not rendered; opening a
  PDF-only or assetless work shows `No readable EPUB asset for "<title>"… PDF reading is not
  implemented yet` in the Reader error state (back to catalog). No PDF viewer/download UI.
- **Text-box rendering / fixed pagination geometry.** Pages are computed by the pure spike
  layout engine (half-em terminal-cell advances, greedy grapheme wrapping, fixed 360×520
  geometry). Actual Vulkan font metrics/shaping differ; long lines can break mid-word (visible
  as “N / othing” etc), images are `[image: alt]` placeholders, no real image decoding,
  justification, hyphenation, bidi/RTL, CSS cascade, or interactive selection. Layout is
  computed once synchronously on open on the UI thread.
- **Simple dwell rule.** Evidence is evaluated only on Prev/Next or leaving the Reader via
  Library; there is no timer flush without an event, no visibility/background lifecycle
  accounting, and force-stopping while sitting on a page loses un-emitted dwell evidence.
  Resume relies on the server reading response (no local position file); cached EPUB bytes live
  in `files/books/<asset_id>.epub`.
- **Basic outbox / conflicts.** Outbox is a plain app-private line file; pushes fetch
  `/sync/status` first and retry once on 409 epoch mismatch. Accepted/duplicate/rejected op ids
  are all dropped per the required behavior (retryable rejections are logged in
  `last_sync_result` rather than kept), conflict-copy details are ignored, and only push is
  implemented (no pull/snapshot merging or annotation sync).
- **No highlights/annotations UI** yet; no notes/bookmarks/selection interactions beyond the
  reader pages. No local reading-state patch UI.
- **No TLS/Keystore still:** plain HTTP/1.1 only (dev cleartext), Bearer token plaintext in
  app-private `redspine.conf`, debug build `debuggable=true`, blocking network on UI thread with
  the existing 5 s connect timeout/no read timeout. No physical arm64 device; emulator uses
  ARM64 translation on x86_64 SwiftShader.
- Status display `covered` refreshes when the book is opened (from server reading); it is not
  re-fetched after each page turn, though `Sync seq` updates from push responses.

---

# v0.4.0 extension — highlight/note annotations with sync (2026-12-23)

**Verdict:** **Implemented and runtime-verified on the Android 15 emulator against the real
`<tmp>/redspine-server`.** The EPUB reader now selects canonical line ranges (single
line or a start/end line range on the current page), saves a highlight with an optional note
through the existing durable outbox and `POST /api/v1/sync/ops` as `annotation.create`, loads
server annotations (including deleted tombstones) from `GET /api/v1/works/{id}/reading`, displays
markers on highlighted lines plus a saved highlights list with Delete, and deletes through
`annotation.delete`. All **24 core tests**, **65/65 reader runtime checks**, and **56/56 legacy
runtime checks** pass.

## 1. New / changed files

| Path | Purpose |
|---|---|
| `core/reader.blood` | Added `ReaderLine { text, start, end }` and `ReaderPage.line_ranges` (canonical global `[start,end)` code-point spans parallel to display `lines`), plus `flow_href`; added `select_lines(page, a, b) -> Option<LineSelection>` (sorted single/multi-line selection with joined quote), `truncate_utf8` (grapheme-safe <=1000-byte quote cap), `build_annotation_create_op` (validates `start < end && end <= coord_total`), and `build_annotation_delete_op`. |
| `core/app.blood` | Added `ReadingAnnotation` DTO + `ReadingView.annotations`; `AnnotationItem`, highlight mode/selection/note state, `ReadingAnnotationsLoaded`/`ReaderRefreshFailed`, `EnterHighlightMode`/`CancelHighlight`/`TapLine`/`HighlightNoteChanged`/`SaveHighlight`/`DeleteHighlight`/`RefreshReader` messages; tombstone filtering and pending-create retention; annotation op enqueue; Reader UI Highlight/Refresh tools, line tap selection with `[H]`/`[SEL]` markers and coloured line styles, optional Note field, Save highlight/Cancel, highlights panel (quote, anchor/range, note, Delete highlight); status fields `highlights`, `highlights_on_page`, `highlight_mode`, `highlight_sel_start/end`, `highlight_selection_quote`, `highlight_note`, `highlight_error`, `highlight_list`, `reading_annotations_fetches`. |
| `core/reader_tests.blood` | 4 new native tests (24 total): line canonical ranges/selection, annotation builder validation/quote truncation, highlight selection + outbox roundtrip + delete tombstone + server refresh filtering + status, and reading JSON annotations parsing + highlight-mode draw. |
| `abi.blood` | `do_open_book` now loads `view.annotations` from `/reading` and applies `ReadingAnnotationsLoaded`; added `do_refresh_reading`/`want_reader_refresh` to re-fetch `/reading`; pending-loop and event conditions include reader refresh. Uses the same persistent `files/outbox.txt` and sync push/409 retry path. |
| `scripts/reader_runtime_test.py` | Preserved all 47 prior checks and added 18 highlight/note checks: open page 3 -> Next to text page 4, enter highlight mode, tap a line, type `note42` via `adb shell input text`, save, verify status/server annotation fields and `personal_seq`, navigate Library + reopen and verify loaded from `/reading`, reader Refresh fetch, delete, verify server active annotation gone (tombstone), `personal_seq` advanced, refresh after delete stays hidden. Evidence in `evidence/reader/`. |
| `evidence/reader/` | Refreshed 65/65 transcript, highlight status files, `reading-after-highlight.json`, `reading-after-delete.json`, `sync-status-after-highlight.json`, `sync-status-after-delete.json`, and screenshots `08..14*.png`. |
| `artifacts/` | Rebuilt/signed APK + SHA256SUMS + verification logs; `tests.txt` updated to 24 tests. |

## 2. Annotation architecture

- **Canonical lines:** every laid-out text line carries `start = base + line.cp_start` and
  `end = base + line.cp_end` in `epub_text_v1` code-point units; image placeholder lines use
  the page's canonical range (the synthetic unit for image-only pages). The layout also emits
  whitespace-only gap lines; these are exposed in `line_ranges` but are not selectable via taps
  and Save rejects an empty quote. Selection start/end lines are sorted, single-line selection is
  allowed, and the quote is the trimmed line texts joined by spaces, truncated at a grapheme
  boundary to <=1000 bytes (therefore <=1000 scalar values).
- **Create op:** `annotation.create` includes top-level `op_id`, `type`, `hlc`, `base_seq:0`,
  `annotation_id` (UUIDv7 generated with `make_op_id`/same scheme as existing ops), `asset_id`,
  and payload `{annotation_id, asset_id, kind:"highlight", anchor:"lines:<start_line>-<end_line>",
  range:[global_start,global_end], quote, note, style:"yellow", chapter_title:<flow href or "">,
  conflict_of:""}`. Range is validated `start < end && end <= coord_total`; HLC uses the same
  `next_hlc` clock/counter scheme as position/evidence ops. The line range is page-local line
  indices; canonical global offsets live in `range`. Server-side accepted payload verified in
  `reading-after-highlight.json`.
- **Delete op:** `annotation.delete` includes top-level `annotation_id` and payload
  `{annotation_id, base_seq:0}`. Deleting removes/marks the local highlight, records a tombstone,
  enqueues the op, and triggers sync.
- **Pull/display:** opening the reader and the Reader **Refresh** button both fetch
  `GET /api/v1/works/{id}/reading`. Non-deleted annotations for the current asset (and not
  tombstoned or pending-delete in the outbox) populate `AppState.highlights`. A highlight appears
  on a page when its canonical range intersects any page range; highlighted line rows show
  `[H]` plus yellow styling, and the highlights panel/lists quote, `lines:x-y` anchor, canonical
  range, note and a Delete highlight button. Optimistic local highlights whose create op is still
  pending are retained across reads. The server currently returns deleted annotations as tombstone
  records with `deleted:true`; the client filters them out and refresh keeps them hidden (runtime
  test asserts no active non-deleted record remains).

## 3. Commands and observed outputs

```sh
cd <repo>/packages/android
export PATH=<blood-bin>:$PATH
./run-tests.sh
./build-apk.sh
python3 scripts/reader_runtime_test.py
python3 scripts/runtime_test.py
```

`artifacts/tests.txt`:

```text
ok: check
ok listed=0 picked=24 executed=11 passed=24 failed=0 skipped=0 refused=0 cached=13
ok: check
```

Final build: `artifacts/redspine-android-debug.apk` **1,933,740 bytes (1.9 MiB)**, SHA-256
`909f383d6ef0dcb0204053f1707cdf6ccd13d915012a5f59f3849e9c7ebe0137`; v3 signed, 16 KiB aligned,
arm64-v8a, no `classes.dex`, package `dev.luis.redspine.app` versionCode 2 / versionName 0.2.0
(manifest version unchanged).

Reader runtime excerpt (`evidence/reader/reader-runtime-test.txt`):

```text
[PASS] reopen reader for highlight flow — page=3 range=537..538
[PASS] Next moves to text page 4 for line highlight — page=4 range=538..704
[PASS] Highlight button enters highlight mode — highlight_mode=1
[PASS] tapping a line selects a canonical line range — line=1..1 quote='Chapter Three'
[PASS] note field accepts adb input text — note42
[PASS] Save highlight creates one local highlight and exits mode — highlights=1 on_page=1
[PASS] status.txt highlight list shows quote, line range and note — highlight_list='00000000-...|539-552|Chapter Three|note42'
[PASS] server reading returns synced highlight with matching range/quote/note/anchor — {'annotation_id': '00000000-...', 'asset_id': '01a2a209-...', 'kind': 'highlight', 'anchor': 'lines:1-1', 'quote': 'Chapter Three', 'note': 'note42', 'style': 'yellow', 'chapter_title': 'ch3.xhtml', 'range': {'start': 539, 'end': 552}, 'deleted': False, 'conflict_of': ''}
[PASS] server personal_seq advanced after annotation.create — 10 -> 11
[PASS] annotation.create accepted cleared from outbox — outbox=0 disk=''
[PASS] highlight persists across Library + reopen (loaded from /reading)
[PASS] Reader Refresh fetches /reading while keeping highlight visible — fetches=4 highlights=1
[PASS] Delete highlight removes it locally and syncs delete — highlights=0 outbox=0 last=accepted 1 dup 0 rejected 0
[PASS] server reading no longer returns active deleted highlight (tombstone only) — remaining=[{... 'deleted': True, 'conflict_of': ''}]
[PASS] server personal_seq advanced after annotation.delete — 13 -> 14
[PASS] deleted highlight stays hidden after reader refresh (tombstone ignored) — highlights=0 list=''
[PASS] logcat crash buffer empty
...
SUMMARY: 65/65 checks passed, 0 failed
```

Legacy runtime: `SUMMARY: 56/56 checks passed, 0 failed` (pairing, catalog, status,
refresh/relaunch/rotation/search/forget/manual-pair/401/recovery preserved; final paired catalog
with 3 books; no token in logs/status/evidence/server log; crash buffer empty).

Screenshots visually inspected in `evidence/reader/shots/`:

- `08-reader-before-highlight.png`: Reader page 4 with Highlight/Refresh tools and no highlights.
- `09-highlight-mode.png`: Highlight mode showing selection hint, Note (optional) field,
  Save highlight / Cancel, and page lines.
- `12-highlight-saved.png`: highlighted line marked `[H] Chapter Three` in yellow, header
  `Highlights: 1 · on this page: 1 · highlighted`, highlights panel with quote, `lines:1-1 ·
  range 539..552`, `Note: note42`, and full-width Delete highlight button.
- `13-highlight-reloaded.png`, `14-highlight-deleted.png`: reloaded marker and removed list
  after delete.

## 4. Verified vs limitations

**Verified**

- 24 native core tests pass (13 existing + 7 v0.3 + 4 new), including line canonical ranges,
  single/multi-line selection, whitespace-line rejection, create/delete builders, invalid-range
  refusal, quote cap, UUIDv7/op-id format, outbox roundtrip/push body, tombstone refresh filtering
  and status/UI draw.
- Fresh APK builds/signs v3 with 16 KiB alignment, arm64-v8a, no `classes.dex`.
- Real server + emulator: highlight mode, line tap selection, note typing via `adb input text`,
  save, status and server annotation match (`range/quote/note/anchor/style/chapter/conflict_of`),
  `personal_seq` advance, outbox clear, reload from `/reading` after Library + reopen, reader
  Refresh, delete + tombstone/active removal + `personal_seq` advance, refresh after delete,
  crash-free logcat, no tokens in status/outbox/logcat/evidence/server log, legacy 56/56 pass.

**Limitations / not verified (honest)**

- **Line-based text selection only**: selection is by layout lines (start/end line), not arbitrary
  character/glyph offsets. Whitespace-only layout gap lines cannot be selected; a multi-line range
  includes any whitespace gaps between selected text lines. The quote is line text joined by spaces
  and truncated to <=1000 bytes; quote is not an exact substring if line breaks/whitespace gaps are
  involved.
- **No cross-page selection**: start/end selection is limited to the current page; turning pages
  clears an in-progress selection. Image-only pages expose the image placeholder line, but the
  selection flow is intended for text lines.
- **No note editing/patch UI**: a saved highlight cannot be edited after creation (delete and
  recreate only); notes are single-line text fields (empty note allowed) and rely on the existing
  hardware-key/adb printable-key bridge because the stock soft IME is still unimplemented.
- **No conflict resolution UI**: `conflict_of` is sent as `""` and conflict-copy details from
  push responses are logged in `last_sync_result`/ignored as before; deleted tombstones from the
  server are filtered but there is no tombstone history screen. Local tombstones are in-memory for
  the session (pending delete ops in the persisted outbox are also honored after relaunch).
- **No local annotation cache**: highlights/notes load from server `/reading`; an offline create
  is queued in `outbox.txt` but its optimistic highlight is not restored after relaunch until
  sync + reading refresh. Existing outbox semantics remain: accepted/duplicates/rejected clear,
  rejections are recorded in `last_sync_result` and dropped, 409 refetches/retries once.
- **Existing limitations unchanged**: EPUB reflowable only (no PDF), fixed text-box pagination
  geometry/font metrics, dwell evidence only on page turn/leave, plain HTTP/1.1 only (no TLS),
  Bearer token plaintext in app-private `redspine.conf` (no Keystore), debug `debuggable=true`,
  blocking network on UI thread with 5 s connect timeout/no read timeout, no physical arm64
  device (emulator ARM64 translation on x86_64 SwiftShader), no accessibility tree/clipboard/share/
  background bridges, and app-private file paths hardcoded to `dev.luis.redspine.app`.

# Extension — Android PDF fixed-pages reader (2026-12-23)

The Android reader now opens PDF assets on-device with the v1 `fixed_pages` coordinate
space (page `p` ↔ canonical unit `[p, p+1)`). EPUB remains preferred when a work has both
an EPUB and a PDF; PDF-only works open directly.

## 1. New / changed files

| File | Purpose |
|---|---|
| `pdfium_shim.c` | C ABI shim over PDFium loaded lazily via `dlopen("libpdfium.so")`: open copied in-memory PDF bytes, page count, fit-in-max-dim raster dimensions, BGRA→RGBA8 render on a white page background. No headers/link-time PDFium dependency. |
| `tools/fetch-pdfium.sh`, `third_party/pdfium/README.md` | Pinned PDFium `chromium/8218` (`android-arm64`) download with archive and `libpdfium.so` SHA-256 verification; binary is gitignored. |
| `build-apk.sh`, `package.blood` | Compile/link the PDFium shim into the Blood cdylib, package `libpdfium.so` in the APK, keep the pinned fetch step in the build. |
| `core/reader.blood` | `ReaderBook.kind/source_path`, `pdf_reader_pages`, `build_pdf_reader_book`, `pdf_page_count_matches`, `PDF_LAYOUT_FINGERPRINT = "pdf_pages_v1"`, `PDF_LOCATOR_KIND = "fixed_pages"`, and `build_position_op_kind` (existing EPUB `build_position_op` kept). |
| `core/app.blood` | `find_ready_pdf`; PDF state (image, rendered page/dims, pending render, diagnostic, evidence-disabled, initial position reason); `PdfDocumentReady`/`PdfPageCountMismatch`/`PdfPageReady`/`PdfRenderFailed` messages; PDF reader UI branch (progress, diagnostic/error, page image fit within 370×520 dp, Prev/Next, shared Library/header); PDF status fields; highlight UI hidden for PDF pages. |
| `abi.blood` | `AppHost` owns the PDFium document handle, cached path and host image id; `Pdfium` extern service; `do_open_book` downloads/caches `files/books/<asset>.pdf` and builds the fixed-pages book; `pdf_sync` validates PDFium page count against server `coord_total` (mismatch disables evidence/position sync with a `page_count_mismatch` diagnostic), rasterizes the current page at max dim 1024 px, uploads/replaces the image, and releases it when leaving the reader. |
| `host/pkg/ui/android/host/vulkan_image_android.c/.h`, `shaders/image.vert/.frag`, `shaders_image_spv.h` | Vulkan 1.1 sampled-image pass: uploaded straight-alpha sRGB RGBA8 textures, banded image draw between quads and text, rounded clip coverage, tint, `ImageInst` instancing, per-frame vertex/staging buffers, deferred GPU teardown, layout transitions. |
| `host/pkg/ui/android/host/android_renderer.h`, `native_activity.c`, `vulkan_android.c` | Renderer `image_upload`/`image_release` callbacks; `blood_ui_image`/`blood_ui_image_release`; minimal `blood_ui_capabilities/adopt/set_theme/set_min_size` shims so `ui.Window.adopt(...).replace_image(...)` works from inside event dispatch; present waits all frame fences when image work is pending and rebuilds the image pipeline on swapchain recreate. |
| `core/reader_tests.blood` | 2 new tests (26 total): fixed-pages book/range/resume/position-op kind; PDF state validation wait, `PdfDocumentReady` jump/open position, page-ready status, dwell-gated `[0,1)` evidence with `pdf_pages_v1`, short-dwell no evidence, mismatch disabling sync, render failure and BackToCatalog cleanup. |
| `scripts/pdf_runtime_test.py` | End-to-end emulator runtime test: upload `spikes/s3-pdf/fixtures/simple_2page.pdf` through the real server pipeline, verify `fixed_pages` asset + original bytes endpoint, pair app, open PDF → PDFium raster → 1024×768 page image, initial `fixed_pages` position, dwell + Next → `[0,1)` evidence + page 2 position, short-dwell Prev → position only, relaunch → resume page 2 + `jump`, screenshots and token/log/DB checks. |
| `evidence/pdf/`, `evidence/reader/` | PDF runtime transcript/json/screenshots; refreshed EPUB reader regression transcript with the new APK. |

## 2. Verified results

- `packages/android/run-tests.sh`: **26/26** native core tests pass.
- `python3 packages/android/scripts/pdf_runtime_test.py`: **37/37** checks pass
  (`evidence/pdf/pdf-runtime-test.txt`); APK installed with `libpdfium.so`; page 1
  screenshot (`evidence/pdf/shots/02-pdf-page1.png`) visually shows the red box, line,
  "Blood pkg/pdf + PDFium spike" and blue "Redspine S3 - page one" bar; page 2/resume
  screenshots captured.
- `python3 packages/android/scripts/reader_runtime_test.py`: **65/65** EPUB/highlight
  regression checks still pass with the new APK.
- APK: `artifacts/redspine-android-debug.apk` **5,509,620 bytes**, SHA-256
  `16b69f996008f7a0b35576dbb6c2ff3668c697ea5d9835dc8cb29d53e417474f`; contains
  `lib/arm64-v8a/libredspine_android.so` (1,955,176 B) and `lib/arm64-v8a/libpdfium.so`
  (6,778,064 B, deflated).

## 3. PDF runtime transcript excerpt

```
[PASS] server asset is fixed_pages PDF with 2 pages — format=pdf space=fixed_pages total=2 ...
[PASS] server asset file endpoint serves the original PDF bytes — status=200 bytes=1771 etag=...
[PASS] PDF page raster image is 1024x768 (400x300 fixture at max dim 1024) — image=1024x768 renders=1
[PASS] initial PDF position synced as fixed_pages page 1 global_offset 0 — kind=fixed_pages page=1 offset=0 ...
[PASS] server evidence covers PDF page 1 canonical range [0,1) — ranges=[{'start': 0, 'end': 1}] covered=1
[PASS] server position advanced to fixed_pages page 2 global_offset 1 progression 500 — kind=fixed_pages ...
[PASS] Prev syncs fixed_pages page 1 offset 0 with short dwell — ...
[PASS] short PDF dwell adds no evidence range for page 2 — ...
[PASS] reopen resumes PDF at server-saved page 2 (offset 1) — page=2 resumed=1 range=1..2
[PASS] resume emits fixed_pages jump position at page 2 — page=2 offset=1 reason=jump kind=fixed_pages
SUMMARY: 37/37 checks passed, 0 failed
```

## 4. Verified vs limitations

- **Implemented/verified:** PDF-only works open from the real catalog; original PDF cached
  app-privately; PDFium page count validated against server `coord_total`; on-device
  rasterization and Vulkan image display; page navigation; dwell-gated `fixed_pages`
  evidence and position sync; resume/jump; mismatch disables evidence/position sync;
  EPUB reader/highlight regression remains 65/65.
- **Not yet:** PDF zoom/pan/rotation UI, PDF text search, PDF highlights/notes (hidden for
  PDF pages per v1), PDF TOC/bookmarks UI; Android TLS/Keystore/soft IME; host emulator
  runtime in hosted CI; physical-device runtime.


# Extension — Android HTTPS/TLS + Keystore-encrypted token storage (2026-12-23)

## 1. Implemented

- **HTTPS/TLS egress (`android_platform_shim.c`, JNI):** URL parsing now accepts
  `http://host:port` and `https://host[:port]` (default port 443; IPv4, lowercase
  localhost or DNS hostname). HTTPS requests run on a native worker thread and use Android's
  platform `HttpsURLConnection` with certificate-chain + hostname verification from the
  platform TLS stack. An explicit CA file (`ca_file=` in config, app-private PEM) adds
  private/test trust anchors like `packages/egress`; verification is never disabled and
  there is no plaintext fallback for `https://`.
- **Keystore token storage (`android_platform_shim.c`, JNI):** bearer tokens are encrypted
  with AndroidKeyStore AES-256-GCM (non-exportable key alias `redspine_token_v1`, random
  12-byte IV) and persisted as `token_enc=v1:<ivhex>:<cthex>`. Config/format code never
  writes plaintext `token=`; legacy plaintext config is migrated on bootstrap; Forget and
  401 save paths delete the key. Bootstrap decrypts the token before applying config.
- **Native host:** captures `ANativeActivity->vm` and passes it to the platform shim
  (`redspine_android_platform_set_vm`); `blood_ui_capabilities/adopt/set_theme/set_min_size`
  shims remain from the PDF work.
- **Runtime tests adapted:** base/reader/PDF suites now verify server state through the
  owner Web session instead of reading a plaintext token from config, and assert config has
  `token_enc=v1:…`, no `token=`/no `sng_` plaintext, and no ciphertext/token in
  status/logcat/evidence/server logs.
- **New `scripts/tls_runtime_test.py`:** runs the real server behind a local TLS proxy with
  a generated test CA and verifies HTTPS pair/catalog/status, EPUB binary download and
  reading GET, sync-ops POST over TLS, TLS 1.2+, Keystore decrypt on relaunch, Forget
  deleting config+key, rogue-CA and hostname-mismatch rejection before any HTTP request,
  fresh Keystore key on recovery, and old ciphertext failing after key deletion.

## 2. Verified results

| Suite | Result |
|---|---|
| `packages/android/run-tests.sh` (core) | **26/26** |
| `scripts/tls_runtime_test.py` | **41/41** |
| `scripts/runtime_test.py` (base) | **57/57** |
| `scripts/reader_runtime_test.py` (EPUB/highlights) | **65/65** |
| `scripts/pdf_runtime_test.py` (PDF fixed_pages) | **37/37** |

APK: `artifacts/redspine-android-debug.apk` **5,546,484 bytes**, SHA-256
`8f31f1e80758403b287aab69ed75dcff0e87317216eb42997e90f0ddbc3af404` (arm64-v8a, contains
`libredspine_android.so` + pinned `libpdfium.so`).

TLS runtime evidence excerpt (`evidence/tls/tls-runtime-test.txt`):
- HTTPS auto-pair/catalog/status over `https://127.0.0.1:18443` with `ca_file`; TLS 1.2+.
- EPUB download + `/reading` GET + `POST /api/v1/sync/ops` went over HTTPS; server read
  `covered=302 ranges=[0,302]`.
- Token persisted as `v1:…` ciphertext; relaunch decrypted via Keystore with same device row.
- Rogue CA: `SSLHandshakeException: Trust anchor for certification path not found`, zero
  HTTP requests/device rows.
- Wrong hostname: `SSLPeerUnverifiedException: Hostname 127.0.0.1 not verified`, zero HTTP
  requests/device rows.
- Forget removed config + key; old ciphertext left app in Pairing; recovery pairing created
  new ciphertext/key; logs/status/server log contain no token/ciphertext.

## 3. Not yet

Android soft-keyboard IME polish, PDF zoom/pan/TOC/search, cross-page selection/note edit UI,
metadata cache/claims/jobs, IRC acquisition worker, sync compaction/archive, hosted emulator
runtime in CI (preview bundle CI now added for server+web), physical-device testing.

# Extension — EPUB contents + in-book search (2026-12-23)

- **EPUB contents:** `open_epub` now extracts a table of contents from EPUB3 nav documents
  (`properties="nav"`), EPUB2 NCX (`application/x-dtbncx+xml`), or falls back to each spine
  item's first heading/title. `ReaderBook.toc` maps entries to reader pages; the Android
  reader shows a Contents panel with chapter/page buttons and jumps with a synced
  `position.update` (`reason: jump`).
- **In-book search:** `reader.search_pages` finds case-insensitive ASCII substring matches
  across laid-out pages (one hit per page with snippet). The reader Search panel has a
  query field, Find, result summary, Prev/Next hit, and a clickable hit list; jumps sync
  positions and respect dwell-gated evidence.
- **PDF remains MVP:** fixed-pages reading, PDFium raster, zoom/TOC/search deferred per
  current priority on EPUB + WebView.
- **Verified:** core **27/27**; EPUB/highlight runtime **72/72** (new TOC open/jump and
  search/find/next-hit checks); base **57/57**, PDF **37/37**, TLS **41/41**; APK
  **5,571,060 bytes**, SHA-256 `b69aa1a5d9ed004f207382ee7a889c4d72b95ef12d65d227ecb1f7691644172e`.
  Evidence: `evidence/reader/reader-runtime-test.txt`, screenshots `15-epub-contents.png`,
  `16-epub-toc-jump.png`, `17-epub-search-open.png`, `18-epub-search-results.png`,
  `19-epub-search-next-hit.png`.

# Extension — EPUB/PDF page bookmarks (2026-12-23)

- **Reader bookmarks:** the Reader header now has **Bookmark** and **Marks (N)** buttons for
  both EPUB and PDF books. Bookmark adds a page-anchored annotation (`kind=bookmark`,
  anchor `page:<1-based>`, single-unit canonical range at page start, first line/PDF page
  label) and opens a bookmarks panel listing page/label/anchor with **Jump** and **Delete
  bookmark**. Jump navigates with `position.update reason=jump` and closes the panel; delete
  emits `annotation.delete` and tombstones it. Server annotations are split into
  `bookmarks` vs `highlights` by kind; page marks are not counted as highlights.
- **Core:** `reader.build_bookmark_create_op` validates/truncates range and label;
  `AppState.bookmarks/bookmark_panel_open/bookmark_error`, `AddBookmark/DeleteBookmark/
  JumpBookmark/ToggleBookmarks`, bookmark helpers and status fields
  (`bookmarks/bookmarks_on_page/bookmark_panel_open/bookmark_error/bookmark_list`).
- **Tests:** `packages/android/run-tests.sh` → **29/29** core tests (bookmark builder,
  add/list/jump/delete, server annotation split, tombstone filtering, draw). EPUB runtime
  `scripts/reader_runtime_test.py` → **82/82** checks (add on page 2, server
  annotation kind/anchor/range/quote/chapter, outbox clear, reload across Library + reopen,
  Marks panel open, Prev then Jump back to page 2 + server jump position, Delete + server
  tombstone). PDF runtime `scripts/pdf_runtime_test.py` remains **37/37**.
- **Artifact:** APK **5,595,636 bytes**, SHA-256
  `161e39a92c7bccefceefc3b0e68e6b1c957002ba4a4fc005af5774a0e512bf2d`. Evidence screenshots
  `evidence/reader/shots/20-epub-bookmark-saved.png`,
  `21-epub-bookmarks-panel.png`, `22-epub-bookmark-deleted.png` and JSON/status files.
- **Limits:** bookmarks are page-level (no custom label editing); page-turn selection is not
  cross-page; PDF TOC/zoom/search remain out of scope for the PDF MVP.

# Extension — compacted sync retention indicator (2026-12-23)

- **Core:** `AppState.min_retained_seq` captures `SyncStatus.min_retained_seq` (default 1,
  reset on forget); `sync_line` appends `· log compacted through N` once retention advances;
  `status_summary` emits `min_retained_seq=N`. Server `/sync/status` now includes extra
  `snapshot_seq`/`active_ops`/`archived_ops` fields; Android's JSON decoder ignores them.
- **Tests:** `packages/android/run-tests.sh` → **30/30** core tests (new compacted retention
  status line/summary + clear-on-forget test). Base emulator runtime
  (`scripts/runtime_test.py`) re-verified **57/57** on the M19 APK; outbox push path unchanged
  (EPUB 82/82, PDF 37/37, TLS 41/41 previously verified).
- **Artifact:** APK **5,595,636 bytes**, SHA-256
  `2a12ae7518b0467b95406a20a9ed1b3f984b6592b0be21da6598142c37a4de1b`.

# Extension — PDF outline/TOC, text search, zoom and pan (2026-12-23)

- **PDFium shim:** resolves bookmark/text/render-matrix symbols and adds `redspine_pdfium_toc`
  (binary `RTOC` v1 outline: page/depth/UTF-8 title, nested bookmarks), `redspine_pdfium_page_text`
  (normalized UTF-8 page text) and `redspine_pdfium_render_view` (matrix-rendered zoom/pan crop,
  upright orientation, 100–400%, 8M-pixel cap).
- **Core/UI:** `decode_pdf_toc`, `pdf_page_lines`, `apply_pdf_content` attach extracted outline
  and text to fixed pages so the existing EPUB search engine and TOC panels work for PDFs.
  New `PdfContentLoaded`, `PdfZoomIn/Out/Reset`, `PdfPanLeft/Right/Up/Down` messages; state adds
  `pdf_zoom_percent`, `pdf_pan_x`, `pdf_pan_y`, `pdf_has_text`, `pdf_content_loaded` (status
  mirrors these). PDF UI adds Contents/Search row, Zoom -/Zoom +/percent row, and pan row when
  zoomed; host extracts outline/text once on open and renders at max 1024px (100%) or 2048px
  (>100%).
- **Tests:** `packages/android/run-tests.sh` → **32/32** core tests. New outline+text fixture
  `core/fixtures/pdf_outline_2page.pdf`; `scripts/pdf_runtime_test.py` → **47/47** checks on the
  emulator (existing 37 plus outline extraction/panel/jump, search `second page` hit/jump,
  125%/150% re-render dimensions, pan state + changed raster, Zoom - center reset, 100% reset
  button; upload polling fixed for async ingest). Screenshots `evidence/pdf/shots/07-pdf-toc-open.png`
  … `12-pdf-panned.png`.
- **Artifact:** APK **5,620,212 bytes**, SHA-256
  `4850a7247688727b4950749476a08fb5feb34a0f78969f12803d2b9b167a4483`.
- **Limits:** button zoom/pan only (no pinch/drag), one match per page, ASCII case-insensitive
  search, no PDF text layer for scanned files, no PDF rotation/highlights/notes.
