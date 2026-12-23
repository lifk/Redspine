# Sanguine Web admin — Blood Web (`sanguine_web`) M2 wiring

Date: 2026-12-22  
Package: `sanguine/packages/web/` (`Package { name: "sanguine_web" }`)  
Compiler: `/tmp/opencode/blood-bin/v0.0.19/blood` (Blood v0.0.19)  
Host: Firefox 161.0 headless via Marionette (no Node/npm, no external JS deps)  
UI entry: `sanguine_web.web` → `web/surface.wasm`, served same-origin at `/admin`

## Outcome

- **Real Blood wasm UI wired to the server API: WORKS.** The Blood `ui.web` app implements
  initial boot (`GET /api/v1/setup/status`), first-run Setup (username, password, optional
  library name → `POST /api/v1/setup` → automatic `POST /api/v1/auth/web-login`), Login
  (Enter/click, error state), catalog header (library/server, signed-in user, Refresh, Sign out),
  search (`GET /api/v1/works?q=...`), book list (loading/empty/error states, title/authors),
  Add book form (title, comma-separated authors, optional subtitle → `POST /api/v1/works` with
  `X-CSRF-Token`), Sign out (`POST /api/v1/auth/web-logout` with `X-CSRF-Token`), and
  re-login. The CSRF token lives only in wasm `State.model.csrf`; nothing is written to
  `localStorage`/`sessionStorage`.
- **Wasm HTTP bridge (zero wasm imports, zero npm):** Blood cannot issue async browser fetch
  itself, and stock `pkg/ui/web/js/window.js` deliberately instantiates wasm with `{}` and
  rejects any wasm import (`WebAssembly.Module.imports(module).length` throws). Blood v0.0.19
  does support wasm host imports (`extern service` + `--allow-undefined`, see
  `docs/guide/ffi.md`), but async fetch still needs a JS→wasm response callback. Instead of
  changing that contract we added an export-driven bridge to our copied host:
  - Blood `@export("api_poll")` returns the next queued request as a JSON envelope
    `{id, method, path, body, csrf}` (returns needed length if the buffer is too small).
  - Blood `@export("api_deliver")` accepts `(id, status, body bytes)` from JS, decodes UTF-8,
    runs the pure state transition, and calls `s.surface.win.invalidate()` so the next frame
    rebuilds (needed because `Surface` has no public `invalidate` in v0.0.19).
  - Copied `window.js` gains `apiPoll()`/`apiDeliver()`; copied `host.js` `pumpApi()` runs
    after each frame step, performs same-origin `fetch(path, {credentials:'same-origin', ...})`
    (relative path validation, `Accept: application/json`, `Content-Type: application/json`
    for bodies, `X-CSRF-Token` when the envelope carries one), delivers the response body back
    into wasm memory, and triggers the next send. Network failures become status `0`
    problem-shaped bodies rendered as UI errors.
  - `sanguine_web` wasm remains **zero-import** and builds with the stock command.
- **CSP-safe static bundle:** `index.html` has only external `/admin/admin.css` and
  `/admin/host.js` (plus `/admin/surface.wasm` load), no inline styles/scripts. Host mirror
  rules are pre-served in `admin.css`, and the copied host skips its inline `<style>` injection
  when `#sanguine-admin-css` is present. Meta CSP and stub-served CSP header are both:
  `default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; connect-src 'self'; ...`.
  Asset URLs are absolute `/admin/...` so `/admin` without a trailing slash also works.
- **Server-rendered fallback not needed** for this package; the wasm path is the deliverable.
  (The S5 `spikes/s5-web/fallback` remains in the spike.)

## Commands and outputs

Run from `/home/luis/Projects/sanguine/packages/web` with
`PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH`.

### Build, check, tests

```sh
blood build sanguine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
# ok: built sanguine_web.web -> web/surface.wasm
# web/surface.wasm = 887,632 bytes

blood check src
# ok: check

blood test src/model_tests.blood --engine vm
# ok listed=0 picked=12 executed=12 passed=12 failed=0 skipped=0 refused=0
```

Notes:
- `blood check src` scopes checking to `packages/web/src` (12 pure Blood tests pass in the
  VM engine). A workspace-wide `blood check` also loads the other workspace members; during this
  run it was blocked by unrelated in-progress edits in `packages/sync-store` /
  `packages/server`, not by `sanguine_web`.
- Earlier iteration ran the same 12 tests via an isolated temp copy; the final run above is from
  the real package directory.

### Browser smoke (Firefox 161 headless, Marionette, loopback stub)

```sh
python3 scripts/web_smoke.py
# prints flow log, then: WEB SMOKE OK
```

Full output is in `evidence/web-smoke.txt`. Verified end-to-end through the real DOM/pointer
path (typing into the host's HTML inputs, real pointer clicks on `#surface` coordinates):

1. Stub starts with `initialized:false`; page/`web/surface.wasm` boots, calls
   `GET /api/v1/setup/status`, renders **Setup** (Username, Password, Library name,
   Create library).
2. Typing `luis` / `sanguine-pass-123` / `Luis Library` and clicking **Create library**
   sends `POST /api/v1/setup` (201), then automatically `POST /api/v1/auth/web-login` (200),
   and shows the catalog with seeded books **The Left Hand of Darkness** and **Piranesi**,
   header `Luis Library · Sanguine server` + `Signed in as luis (owner)`, Refresh, Sign out,
   Search, and Add book form.
3. Search: typed `Piranesi`, clicked **Search** → `GET /api/v1/works?q=Piranesi` (200); only
   Piranesi remains in the list (screenshot `evidence/web-search.png`).
4. Add book: typed Title `The Dispossessed`, Authors `Ursula K. Le Guin`, Subtitle
   `An Ambiguous Utopia`; clicked **Add book** → `POST /api/v1/works` (201) with
   `X-CSRF-Token` matching the session CSRF and `Content-Type: application/json`; catalog
   refreshed and shows all three books; form cleared.
5. Clicked **Refresh** → list refreshes and still shows the added book.
6. Clicked **Sign out** → `POST /api/v1/auth/web-logout` (204) with `X-CSRF-Token`; returns
   to Login; session popped server-side and cookie cleared (`Max-Age=0`).
7. Wrong password `wrong-password` → `POST /api/v1/auth/web-login` (401) shows
   `Invalid username or password` and stays on Login (screenshot `evidence/web-login-error.png`).
8. Reloaded the page with `initialized:true` → boot calls `setup/status` and shows **Login**
   directly (no Setup).
9. Signed in again `luis` / `sanguine-pass-123` → catalog shows all three books including
   the previously added one; `document.cookie` never contained `sanguine_admin`;
   `localStorage` and `sessionStorage` are both empty; authenticated GETs carried the
   `sanguine_admin` cookie; all login cookies had `HttpOnly; SameSite=Strict; Path=/;
   Max-Age=43200`; no 403 `csrf_failed` occurred.

Screenshots: `evidence/web-setup.png`, `web-catalog.png`, `web-search.png`,
`web-added.png`, `web-logged-out.png`, `web-login-error.png`, `web-login-again.png`.

Standalone stub (optional manual testing):

```sh
python3 scripts/stub_server.py 8792
# open http://127.0.0.1:8792/admin/
```

The stub (`scripts/stub_server.py`) implements `GET /healthz`, `GET /api/v1/setup/status`,
`POST /api/v1/setup`, `POST /api/v1/auth/web-login`, `GET /api/v1/auth/me`,
`POST /api/v1/auth/web-logout`, `GET /api/v1/works?q=`, `POST /api/v1/works`, RFC 9457
problem+json errors, HttpOnly cookie, CSRF header verification, and static `/admin/` serving
with production CSP headers. The parent worker can point the same bundle at the real
`packages/server` instead.

## Files

```
packages/web/
├── package.blood                 # sanguine_web; ui + ui.web; ffi symbols incl. api_poll/api_deliver
├── src/
│   ├── model.blood               # pure state machine, request builders/parsers, validation
│   ├── model_tests.blood         # 12 pure Blood tests (VM engine)
│   └── web.blood                 # Blood draw/on UI + wasm exports (UI hooks + api_poll/api_deliver)
├── web/
│   ├── surface.wasm              # built artifact (887,632 B)
│   ├── index.html                # host markup + meta CSP, /admin asset paths
│   ├── admin.css                 # page CSS + pre-served host mirror rules (CSP style-src 'self')
│   ├── host.js / window.js       # copied stock v0.0.19 host + API bridge & screen-text mirror
│   ├── abi.js, editor.js, render.js, trap.js, ui.wgsl  # stock v0.0.19 files
├── scripts/
│   ├── stub_server.py            # loopback contract stub + static /admin server
│   └── web_smoke.py              # Firefox 161 Marionette end-to-end smoke (self-contained)
├── evidence/
│   ├── web-smoke.txt
│   └── web-{setup,catalog,search,added,logged-out,login-error,login-again}.png
└── RESULTS.md
```

## Artifact sizes and hashes

| Artifact | Bytes |
|---|---:|
| `web/surface.wasm` | 887,632 |
| `web/host.js` | 55,290 |
| `web/render.js` | 42,721 |
| `web/ui.wgsl` | 34,210 |
| `web/window.js` | 14,874 |
| `web/editor.js` | 7,425 |
| `web/abi.js` | 4,138 |
| `web/admin.css` | 2,555 |
| `web/trap.js` | 1,241 |
| `web/index.html` | 969 |
| Web bundle total | 1,051,055 |

SHA-256:

```text
b1d0868e82029b6f2bfd9ba223d5c12b4f2e86446139f184a0d59dd2c1df8fab  web/surface.wasm
974a1038d2c5ca7bf95a4ad318832d060e0883433fedd228922e3cc122d757da  web/index.html
977e1d8f77b0a9e944d2744f9478f720f35572750868a8768a1b945674156f5f  web/host.js
c12c4f347e3a9b65adf6732daf1067b9027bf0571650c847f2ac710e7c754bcc  web/window.js
2baa9fc77c2b517d4e49622c8651e3c53a92abe4f4f3e1a673555577ce865fef  web/admin.css
```

## Host patches vs stock `pkg/ui/web`

- `window.js`: added `apiPoll()` (uses `api_poll`, grows scratch plane if needed) and
  `apiDeliver(id, status, body)` (allocates/copies UTF-8 with `blood_alloc`, calls
  `api_deliver`, frees). Zero-import guard unchanged.
- `host.js`:
  - `send()` calls `pumpApi()` after `paint/sync`; `pumpApi` fetches and delivers, then calls
    `send()` on completion.
  - `paint()` also mirrors canvas text runs into hidden `<pre id="screen-text" hidden>` for
    observable/test assertions (static canvas text is not in the a11y mirror otherwise).
  - `load('/admin/surface.wasm')` instead of relative path.
  - `ensureHostStyle()` returns early when `#sanguine-admin-css` is present (rules are in
    external `admin.css` for strict CSP).
- No npm dependencies, no external network fetches, same-origin only.

## Limitations / gaps

- **Stub, not real server binary:** smoke evidence uses `scripts/stub_server.py` implementing
  this task's contract. Parent should run the same bundle against the real `packages/server`
  (assumed to serve `packages/web/web` at `/admin` and APIs at `/api/v1/*`).
- **Library/server header name after reload:** the contract has no endpoint returning
  `library_name`/`server_name`; after setup the header uses the entered library name, but after
  a fresh page load it falls back to `Sanguine Library · Sanguine server`.
- **Static text accessibility:** interactive controls are real DOM inputs/buttons; static canvas
  text is mirrored into hidden `#screen-text` only for observability, not a full screen-reader
  surface. Keyboard Enter is bound on Setup/Login; full Tab/IME/screen-reader matrix not audited.
- **Renderer:** headless Firefox used Canvas 2D; WebGPU path (`ui.wgsl`) not exercised.
- **State/API scope:** `next_cursor` pagination is ignored (list endpoint returns null here);
  session expiry is handled reactively on 401; client validation mirrors the ≥12-char password
  policy from the design doc; outbox holds at most two queued requests; `surface.win.invalidate()`
  relies on v0.0.19 `Surface` field visibility and should be revisited on pkg/ui upgrades.
- **Tests scoping:** pure tests are selected by `blood test src/model_tests.blood --engine vm`;
  workspace-wide `blood check` is not reliable while other workspace packages are mid-edit.


---

## Real-server browser smoke (2026-12-23)

Added `scripts/web_real_smoke.py`: starts `/tmp/opencode/sanguine-server` on a fresh temp DB with `SANGUINE_WEB_DIR=packages/web/web`, then drives headless Firefox through the real served `/admin` bundle:

1. `/admin` loads Setup (fresh DB).
2. Setup `luis` / `sanguine-pass-123` / `Luis Library` → automatic web login → empty catalog (no stub data).
3. Add `The Left Hand of Darkness` (Ursula K. Le Guin, subtitle) → appears; add `Piranesi` (Susanna Clarke) → both appear.
4. Search `Piranesi` → only Piranesi; keyboard-backspace clear search → both; Refresh keeps both.
5. Sign out → wrong password error → reload → Sign in → both books + `Signed in as luis`; `document.cookie` lacks `sanguine_admin`; web storage empty.
6. Direct SQLite check: `works = ['Piranesi', 'The Left Hand of Darkness']`.

```sh
python3 packages/web/scripts/web_real_smoke.py
# ... WEB REAL SMOKE OK
```

Output: `evidence/web-real-smoke.txt`; screenshots `evidence/real-*.png`. This resolves the earlier "stub, not real server binary" gap for the setup/login/catalog/add/search/logout flows. Still open: WebGPU/headed matrix, reload library-name fallback, sync ops/reader UI, a11y mirror completeness.


---

## Library management extension: uploads, imports review, metadata lookup, work detail (2026-12-23)

Extends the real-server Blood Web admin without changing the existing setup/login/catalog
flows, strict CSP, zero-import wasm bundle, or CSRF-in-wasm-only rule.

### Outcome

- **Upload bridge (host JS + Blood state):** a host file bar (`index.html`, styled by external
  `admin.css`) selects an EPUB/PDF; the Blood Imports screen owns the Upload button, busy/
  notice/error state and flow. Blood queues a normal outbox envelope with method `UPLOAD`,
  path `/api/v1/uploads` and its CSRF token. `host.js` `pumpApi()` routes `UPLOAD` to
  `runUpload()`, which reads the browser `File` and runs:
  1. `POST /api/v1/uploads` JSON `{filename, byte_size}` (same-origin cookie + `X-CSRF-Token`);
  2. sequential `PUT /api/v1/uploads/{id}` raw `Blob` slices of at most 512 KiB with
     `Content-Range: bytes start-end/total` (honours server `chunk_size`, clamped to 512 KiB);
  3. `POST /api/v1/uploads/{id}/complete` with empty body + CSRF; a failed chunk attempts a
     best-effort `DELETE /api/v1/uploads/{id}` cancel;
  4. delivers the real HTTP status/body back through the existing `api_deliver` export.
  Blood parses the complete result: `needs_review` (selects the new staged import, loads detail,
  refreshes imports), `duplicate` (shows **"Already in library"** with format/size, selects the
  duplicate staged row and refreshes imports), `failed` (shows error code), plus HTTP errors.
  Network/validation failures become problem-shaped status `0` / real problem bodies.
- **Imports review screen:** dedicated Imports view (Catalog/Imports nav, unchanged header
  Refresh/Sign out). Lists `GET /api/v1/imports` with state/filename/format/size/title/authors/
  coord_total/spine/pages/error_code; selecting calls `GET /api/v1/imports/{id}`. For
  `needs_review`: editable Title/Authors (comma-separated)/Language/Publisher -> `PATCH`
  `/api/v1/imports/{id}` with CSRF; **Approve as new work** -> `POST .../approve`
  `{"mode":"new"}`; **Approve into existing** buttons generated from the loaded unfiltered
  catalog works list -> `{"mode":"existing","work_id":...}`; **Reject import** -> `POST
  .../reject` `{}` (204). Approve/reject/save refresh imports and works; approval notice
  includes resulting `work_id`/`asset_id`; failed/duplicate/rejected/approved states render
  read-only with explanatory notes and no edit/action controls.
- **Metadata lookup:** Add book panel gains a metadata row (Lookup title / Lookup author /
  Lookup metadata button) using `GET /api/v1/metadata/lookup?q=&author=&limit=5`. Loading,
  empty, validation, and provider-error states; 502 responses are prefixed
  "Metadata provider error". Candidates show title, authors, year, publishers, ISBN13, source,
  and cover URL as text only (no remote images, CSP unchanged). `Use result N` fills the Add
  book form's Title and comma-separated Authors via wasm state; lookup notice identifies source.
  Unknown response fields are ignored by the JSON parsers.
- **Work detail:** each catalog book has a `Details: <title>` button opening a read-only Work
  details screen backed by `GET /api/v1/works/{id}`, showing work/edition/copy/asset metadata
  (format, media type, byte size, state, filename, SHA-256, coord_space, coord_total units,
  coord_version) and Back to catalog. The model also parses nested editions/copies/assets and
  handles 401/404/errors.
- **Scroll/keying fix:** Blood's retained scroll container could remain offset when a screen
  remounted with shorter content (e.g. approved import). Model `view_rev` increments on screen
  navigation, import selection, save/approve/reject/upload completion; scroll containers are
  keyed by `<name>-<view_rev>` so they remount at top instead of leaving controls unreachable.
- **CSP/bundle unchanged:** `index.html` still has only external `/admin/admin.css` +
  `/admin/host.js` and the strict meta CSP (`script-src 'self' 'wasm-unsafe-eval'; style-src
  'self'; connect-src 'self'; img-src 'self' data:`); new upload bar styling is in external
  `admin.css`; no inline styles/scripts. `window.js` untouched; `host.js` gains only the
  upload branch/file-label listener in addition to the existing API bridge. `surface.wasm` is
  **zero-import** (verified by parsing the wasm sections: import section absent/count 0).
  CSRF remains only in wasm `Model.csrf`; web storage still empty.

### Files changed

- `src/model.blood` — new screens/awaits, parsers (ImportDetail/Complete/Approve/Metadata/
  WorkInfo), request builders (patch/approve/reject/metadata/work paths), transitions for
  imports/upload/lookup/work detail, `view_rev`, full reset in `clear_session`, problem codes.
- `src/model_tests.blood` — 9 new pure VM tests (21 total, 12 original unchanged): import list/
  detail parsing and unknown/null fields, request body/path builders, imports list+select+PATCH
  save with CSRF/guards, approve new/existing + 404/409, reject/guards/409, upload envelope +
  needs_review/duplicate/failed/error states, metadata validation/candidates/fill/provider+
  validation errors, work detail parsing/open/404, 401 reset of all new state.
- `src/web.blood` — nav, Imports screen/editor/actions, upload panel, metadata row/results,
  work detail screen, new messages/handlers; existing 12 test-facing flows preserved.
- `web/host.js` — `deliverApi`, `runUpload` chunk bridge, file-label listener; normal API path
  unchanged.
- `web/index.html`, `web/admin.css` — external-styled upload bar/file input.
- `scripts/web_real_smoke.py` — extended real-server Firefox smoke (see below) with wheel
  scrolling/visibility helpers, generated EPUBs, DB assertions.
- `web/surface.wasm` — rebuilt artifact.
- `evidence/real-*.png`, `evidence/web-real-smoke.txt`, `evidence/web-smoke.txt` etc.
- `scripts/stub_server.py` — **not** extended for new endpoints; default `web_smoke.py` still
  exercises the original stub flows only (see Limitations).

### Commands and outputs

Run from `sanguine/packages/web` with `PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH`:

```sh
blood build sanguine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
# ok: built sanguine_web.web -> web/surface.wasm
# surface.wasm 1,044,006 bytes; wasm imports = 0 (parsed sections: [1,3,4,5,6,7,9,10,11])

blood test src/model_tests.blood --engine vm
# ok listed=0 picked=21 executed=21 passed=21 failed=0 skipped=0 refused=0

blood check src
# ok: check

python3 scripts/web_smoke.py
# ... WEB SMOKE OK  (legacy stub flow: setup/login/catalog/search/add/refresh/logout/re-login)
# evidence/web-smoke.txt

python3 scripts/web_real_smoke.py
# ... WEB REAL SMOKE OK
# evidence/web-real-smoke.txt; screenshots evidence/real-*.png
```

`web_real_smoke.py` against `/tmp/opencode/sanguine-server` (fresh temp DB, Firefox 161
headless/Marionette, loopback + real OpenLibrary egress) verified, in addition to the prior
setup/login/add/search/reload flows:

1. Imports screen loads empty; host file picker selects the real
   `spikes/s1-s2-reader/fixtures/mini.epub` bytes (label `mini.epub (3076 bytes)`); **Upload
   file** executes POST create -> PUT chunk (`bytes 0-3075/3076`) -> POST complete via the
   bridge. Imports shows `needs_review`, **"The Quiet River"**, epub, 3076 bytes, coord_total
   704, spine 4, and detail fields.
2. Edit Authors to `Ursula K. Le Guin` -> **Save import** (PATCH with CSRF) shows "Saved import
   metadata"; **Approve as new work** returns work_id/asset_id (notice includes both), selected
   import becomes read-only approved, list shows `State: approved · work <id>`.
3. Nav **Catalog** refreshes works and shows The Quiet River by Ursula K. Le Guin; **Details:
   The Quiet River** calls `GET /api/v1/works/{id}` and displays the approved asset id, epub,
   3076 bytes, SHA-256, coord_space `epub_text`, total **704 units**, version `epub_text_v1`.
4. Back to Catalog; metadata lookup `The Quiet River` returns 5 OpenLibrary candidates (e.g.
   "The quiet river" / Philip Maitland Hubbard / 1978 / Macmillan / ISBN 9780333237601 /
   openlibrary) with cover URL as text and "Use result 1"; clicking it fills Title
   `The quiet river` and Authors `Philip Maitland Hubbard` in the Add book form.
5. Re-enter Imports (scroll remounts at top), upload the same mini.epub bytes again -> complete
   state `duplicate`; UI shows **"Already in library (epub, 3076 bytes)"** and a duplicate
   staged import row with read-only note; no new work/copy.
6. Upload generated `second.epub` ("Second River", Test Author) -> needs_review; **Approve
   into The Quiet River** (existing mode) returns the same work_id and a new asset_id; SQLite
   shows two assets on that work (`mini.epub` 704 units, `second.epub` 96 units, both epub/
   ready).
7. Upload generated `third.epub` ("Third River") -> needs_review; **Reject import** (204) shows
   "Import rejected" / read-only rejected note; no work/asset created.
8. Final SQLite checks: works = `['Piranesi', 'The Left Hand of Darkness', 'The Quiet River']`;
   Quiet River authors = `['Ursula K. Le Guin']`; staged states = `['approved', 'duplicate',
   'approved', 'rejected']`; `web_session` rows 2; `document.cookie` lacks `sanguine_admin`;
   localStorage/sessionStorage empty; no 403 csrf_failed.

Screenshots added: `evidence/real-imports-empty.png`, `real-import-uploaded.png`,
`real-import-approved.png`, `real-catalog-after-import.png`, `real-work-detail.png`,
`real-metadata-lookup.png`, `real-metadata-filled.png`, `real-import-duplicate.png`,
`real-import-existing-approved.png`, `real-import-rejected.png` (plus prior `real-setup`,
`real-catalog`, `real-search`, `real-login-*`, etc. regenerated).

### Artifact sizes and hashes (updated)

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `web/surface.wasm` | 1,044,006 | `68cefeafd9a9d2c6faa97ec135b15624c080157cbcc19cb085d63902880c972f` |
| `web/index.html` | 1,241 | `f92b9fc16d0190b8e5476ca98718a8bf80cf4263321cd11e2823d89cf80c9128` |
| `web/host.js` | 59,728 | `b3e9949905f4ece7f8ab758aa3279ebbf643223adc107dd2b24628ac78b282e5` |
| `web/window.js` | 14,874 | `c12c4f347e3a9b65adf6732daf1067b9027bf0571650c847f2ac710e7c754bcc` |
| `web/admin.css` | 2,942 | `3833f1e023f0bd9858ed732b1311a8f07c75cb81ce6c9c1070af8a0c28d7f014` |
| `web/render.js` | 42,721 | `49a528fb335730ca6138e5d201559971ad2c207d2b3d0b02bfd3fbfe9c772f6e` |
| `web/abi.js` | 4,138 | `ff47e49d6c031cc4cb4e78885b7e9fc6a2dcb57ceb7acba3bfd9a8fffb0c5517` |
| `web/editor.js` | 7,425 | `4d91aab651ea47ae55c2888cb21154d05db535785e6ea256674937c2bc4b0cd3` |
| `web/trap.js` | 1,241 | `b15b8615350ac233ab4683d7dc1cffe09e19bb938b9bd2dbac726eed774de260` |
| `web/ui.wgsl` | 34,210 | `ca6fe22d75da5661a29075faae152e68fc44f506eb202bf587656900af1635c7` |
| Web bundle total | 1,212,526 | — |

`window.js`, `render.js`, `abi.js`, `editor.js`, `trap.js`, `ui.wgsl` are unchanged stock files.

### Limitations / gaps

- **Upload bridge is host-assisted, single-file, single in-flight:** the native file picker is
  a DOM input outside wasm controls; Blood owns flow/state but the host reads the `File` and
  performs chunk fetches. Only an indeterminate "Uploading…" state is shown (no streaming
  percent progress bar); there is no resumable upload after reload, no UI cancel button (DELETE
  only on chunk failure), no queueing/concurrent API calls during upload, no drag-and-drop, and
  the client/size guard mirrors the server's 32 MiB limit. `POST /uploads`'s
  `existing_asset` hint is ignored; duplicate detection is reported after `complete` (which is
  why duplicate uploads still transfer bytes and create a duplicate staged row).
- **Duplicate staged rows are server metadata-poor:** the server stores duplicate staged
  imports with default empty title (`(untitled)`) and octet-stream sniffed format; the UI
  correctly shows all returned fields plus "Already in library" and is read-only.
- **Imports review scope:** existing-work approval lists only the unfiltered `GET /works?q=`
  response (server default limit 50; no in-screen search/pagination for works); no editing of
  `identifiers`/`format`/`coord*`; no delete/undo of staged imports; reject only offered in
  `needs_review`; failed/duplicate/rejected/approved are read-only. `next_cursor` pagination
  is still ignored (server returns null here). No annotations or reader UI.
- **Metadata lookup scope:** UI exposes title + author only (model/path support ISBN but no UI
  field); fixed limit 5; candidate cover URLs are shown as text only (no remote images under
  CSP `img-src 'self' data:`); lookup is in the Add book form only (not the import editor);
  OpenLibrary availability/egress is required for real results; external fields unknown to the
  model are ignored; results are in-memory only.
- **Work detail scope:** read-only metadata; no UI download for `GET /assets/{id}/file`, no
  work/edition/copy editing or deletion, no annotations/reader.
- **Stub coverage:** `scripts/stub_server.py` still implements only the original
  setup/login/catalog endpoints; new upload/imports/metadata/work-detail flows are verified
  against the real server binary via `scripts/web_real_smoke.py`. Running the bundle against
  the standalone stub shows the new screens but those new API calls return 404.
- **Renderer/a11y matrix:** headless Firefox Canvas 2D only; WebGPU/headed platforms not
  exercised; interactive controls are DOM-backed inputs/buttons, static text is mirrored to
  `#screen-text` for observability, not a full screen-reader audit. Fixed 820px surface with
  internal scroll; keyboard/touch/IME matrix for the new screens not audited.
- **Scroll/keying:** screen navigation/actions reset scroll to top via `view_rev`; preserving
  per-screen scroll across nav is intentionally traded for avoiding stale-offset unreachable
  controls.
