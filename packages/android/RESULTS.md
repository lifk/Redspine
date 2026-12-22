# Sanguine Reader Android (v0.2.0) — product wiring results

**Date:** 2026-12-23  
**Package:** `packages/android` (nested workspace; excluded from the repository root workspace)  
**Compiler:** Blood v0.0.19 (`/tmp/opencode/blood-bin/v0.0.19/blood`)  
**Server:** `/tmp/opencode/sanguine-server` built from `packages/server`  
**Verdict:** **Wired and verified on an Android 15 emulator (API 35).** A real Blood
`ui.android` app pairs with the real Blood server using a single-use pairing code, saves and
reuses the Bearer token in app-private storage, fetches the real `/api/v1/works` catalog and
`/api/v1/sync/status`, handles refresh/forget/search/401/offline errors, survives relaunch and
landscape rotation, and passes all 56 automated runtime checks plus 13 native core tests.

---

## 1. What was built

| Path | Purpose |
|---|---|
| `package.blood`, `workspace.blood`, `package.lock` | Root `sanguine_android` cdylib package + nested workspace (`.`, `core`). Links copied C23 host sources; `sanguine-android` is not a root-workspace member. |
| `core/` (`sanguine_android_core`) | Pure Blood UI/model package: screen states, `want_pair`/`want_refresh`/`want_status`/`want_forget` command state, URL validation, pairing-code normalization, JSON DTOs/parsers, HTTP response parser, config/status codecs, snapshot codec, `ui.App<Msg>` screens, and 13 native tests. No network or filesystem I/O. |
| `abi.blood` | `AndroidApp.h` ABI exports (`ANativeActivity_onCreate`, `blood_android_open/close/event/snapshot`), app-private config/status file I/O via `std.sys.Fs`, plain HTTP/1.1 client over `std.sys.Net` TCP, and execution of the core's `want_*` commands. |
| `host/` | Verbatim v0.0.19 Android host C23/Vulkan/JNI sources (same as S4) plus a minimal in-package change: `bridge.c` entry rename to `blood_sanguine_activity_entry` / `blood_sanguine_native_activity_on_create`, and a printable-key helper in `native_activity.c` mapping US-layout printable Android key codes (A–Z, 0–9, space, punctuation, shifted pairs) to `BLOOD_ANDROID_EV_TEXT`. No files outside `packages/android` were changed. |
| `android/AndroidManifest.xml`, `android/res/values/strings.xml` | `dev.luis.sanguine.app`, label `Sanguine Reader`, versionCode 2 / versionName 0.2.0, `hasCode=false`, `debuggable=true` (debug build), `INTERNET`, `usesCleartextTraffic=true` (dev-only), `extractNativeLibs=true`, NativeActivity launch. |
| `build-apk.sh`, `run-tests.sh`, `tools/clang-gnu` | Reproducible cdylib/APK build+sign+verify, pure core checks/tests, and host-test clang wrapper (same as S4). |
| `scripts/runtime_test.py` | Automated real-server + emulator end-to-end test: setup, fixtures, install, config/auto-pair, screenshots, DB/token-hash assertions, refresh/relaunch/landscape/search/forget/manual-pair/401/recovery, memory/logcat; tears down server and stops the emulator. |
| `artifacts/` | `sanguine-android-debug.apk`, `apk-verify.txt`, `apk-badging.txt`, `apk-contents.txt`, `SHA256SUMS`, `build.log`, `tests.txt`, `core-check.txt`. |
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
- **Startup/first event** (`bootstrap`): creates files dir, loads `files/sanguine.conf`, and
  applies it. If a token exists it skips pairing and queues catalog + status refresh. If there is
  no token but a valid URL + code, it auto-pairs once. If neither, Pairing is shown with defaults.
- **Command execution** (`process_pending`): `want_pair` POSTs `/api/v1/auth/pair` with
  `{code, device:{name, platform:"android", app_version:"0.2.0"}}`, saves token/device_id on
  success; `want_refresh` GETs `/api/v1/works?q=&limit=200` with Bearer; `want_status` GETs
  `/api/v1/sync/status` with Bearer; `want_forget` removes the config file; 401 clears stored
  auth and returns to Pairing without retrying the dead token. Results are applied outside
  `App.on`, so the scene is explicitly invalidated before the post-network frame so the new
  screen is presented (first frame shows the loading state).
- **Files:** `/data/user/0/dev.luis.sanguine.app/files/sanguine.conf` (key=value:
  `server_url`, `pair_code`, `device_name`, `token`, `device_id`) and
  `/data/user/0/dev.luis.sanguine.app/files/status.txt` (assertion summary:
  `state`, `screen`, `loading`, `books`, `visible`, `sync_valid`, `sync_seq`,
  `catalog_seq`, `epoch`, `server_time`, `server_hlc`, `device_id`, `server_url`,
  `query`, `error`, `titles`). The token is never written to `status.txt` or logs.

### Host C

Stock v0.0.19 C23/Vulkan/JNI host copied from `spikes/s4-android/host/pkg/ui`. Only package-local
changes:

1. `host/bridge.c` exposes `blood_sanguine_activity_entry`, paired with
   `-DANativeActivity_onCreate=blood_sanguine_native_activity_on_create` in `package.blood`.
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
  `files/sanguine.conf` (mode 0600 via `write_text`/umask, inside the app's private data dir).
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
cd /home/luis/Projects/sanguine/packages/android
export PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH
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

- `artifacts/sanguine-android-debug.apk`: **1,397,164 bytes (1.4 MiB)**, SHA-256
  `af89bb90c2cba5ad6b28a91e0c14fa10d3dc4464a5539bd3cb67968bdacb4bad`
- `apksigner verify`: **Verifies**, APK Signature Scheme **v3** true (v1/v2/v4 false), 1 signer,
  RSA 2048, DN `CN=Sanguine Reader, O=Sanguine, C=US`.
- `aapt2 dump badging`: package `dev.luis.sanguine.app`, versionCode 2, versionName 0.2.0,
  minSdk 28, targetSdk 35, label `Sanguine Reader`, launchable-activity
  `android.app.NativeActivity`, native-code `arm64-v8a`, INTERNET permission, debuggable.
- APK contents: `AndroidManifest.xml`, `resources.arsc`,
  `lib/arm64-v8a/libsanguine_android.so` (1,373,616 B, stored at 16,384 alignment),
  `META-INF/SANGUINE.{SF,RSA}`, `META-INF/MANIFEST.MF`. **No `classes.dex`** (zero Java code).
- `zipalign -c -P 16 -v 4`: **Verification successful** (16 KiB page alignment).
- Host C is compiled by `blood build` with `-std=c23 -Wall -Wextra -Werror` via NDK 29.0.14206865.

---

## 5. Runtime verification on Android 15 emulator

Environment: AVD `sanguine35x` (system-images;android-35;google_apis_playstore;x86_64), Android
15, `abi-list=x86_64,arm64-v8a`, 1080x2400 @ 420dpi, emulator headless with SwiftShader and KVM;
arm64-v8a APK runs under ARM64 translation. Server: real `/tmp/opencode/sanguine-server` on
`127.0.0.1:18090` with temp DB `/tmp/opencode/sanguine-android-rt/sanguine.db`, paired with
`adb reverse tcp:18090 tcp:18090`.

```sh
cd /home/luis/Projects/sanguine/packages/android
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
- **Forget device:** removed `files/sanguine.conf`, cleared books/state, returned to Pairing.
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
- **Token at rest is plaintext** in app-private `files/sanguine.conf`; Keystore encryption is not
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
- Config/status file paths are hardcoded to `dev.luis.sanguine.app`; changing applicationId
  requires updating `FILES_DIR`/`CONFIG_PATH`/`STATUS_PATH` in `core/app.blood`.

---

## Independent parent re-run (2026-12-23)

Re-ran `python3 packages/android/scripts/runtime_test.py` against the freshly built `/tmp/opencode/sanguine-server` (which includes the new sync + metadata routes): exit 0, `SUMMARY: 56/56 checks passed, 0 failed`; evidence refreshed under `evidence/`. Also re-ran `./run-tests.sh`: 13/13 tests pass.
