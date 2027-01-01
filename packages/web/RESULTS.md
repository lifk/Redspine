# Redspine WebView — Blood Web (`redspine_web`) M2 wiring

Date: 2026-12-22  
Package: `redspine/packages/web/` (`Package { name: "redspine_web" }`)  
Compiler: `<blood-bin>/blood` (Blood v0.0.19)  
Host: Firefox 161.0 headless via Marionette (no Node/npm, no external JS deps)  
UI entry: `redspine_web.web` → `web/surface.wasm`, served same-origin at `/admin`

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
  - `redspine_web` wasm remains **zero-import** and builds with the stock command.
- **CSP-safe static bundle:** `index.html` has only external `/admin/admin.css` and
  `/admin/host.js` (plus `/admin/surface.wasm` load), no inline styles/scripts. Host mirror
  rules are pre-served in `admin.css`, and the copied host skips its inline `<style>` injection
  when `#redspine-admin-css` is present. Meta CSP and stub-served CSP header are both:
  `default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; connect-src 'self'; ...`.
  Asset URLs are absolute `/admin/...` so `/admin` without a trailing slash also works.
- **Server-rendered fallback not needed** for this package; the wasm path is the deliverable.
  (The S5 `spikes/s5-web/fallback` remains in the spike.)

## Commands and outputs

Run from `<repo>/packages/web` with
`PATH=<blood-bin>:$PATH`.

### Build, check, tests

```sh
blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
# ok: built redspine_web.web -> web/surface.wasm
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
  `packages/server`, not by `redspine_web`.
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
2. Typing `luis` / `redspine-pass-123` / `Luis Library` and clicking **Create library**
   sends `POST /api/v1/setup` (201), then automatically `POST /api/v1/auth/web-login` (200),
   and shows the catalog with seeded books **The Left Hand of Darkness** and **Piranesi**,
   header `Luis Library · Redspine server` + `Signed in as luis (owner)`, Refresh, Sign out,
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
9. Signed in again `luis` / `redspine-pass-123` → catalog shows all three books including
   the previously added one; `document.cookie` never contained `redspine_admin`;
   `localStorage` and `sessionStorage` are both empty; authenticated GETs carried the
   `redspine_admin` cookie; all login cookies had `HttpOnly; SameSite=Strict; Path=/;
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
├── package.blood                 # redspine_web; ui + ui.web; ffi symbols incl. api_poll/api_deliver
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
  - `ensureHostStyle()` returns early when `#redspine-admin-css` is present (rules are in
    external `admin.css` for strict CSP).
- No npm dependencies, no external network fetches, same-origin only.

## Limitations / gaps

- **Stub, not real server binary:** smoke evidence uses `scripts/stub_server.py` implementing
  this task's contract. Parent should run the same bundle against the real `packages/server`
  (assumed to serve `packages/web/web` at `/admin` and APIs at `/api/v1/*`).
- **Library/server header name after reload:** the contract has no endpoint returning
  `library_name`/`server_name`; after setup the header uses the entered library name, but after
  a fresh page load it falls back to `Redspine Library · Redspine server`.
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

Added `scripts/web_real_smoke.py`: starts `<tmp>/redspine-server` on a fresh temp DB with `REDSPINE_WEB_DIR=packages/web/web`, then drives headless Firefox through the real served `/admin` bundle:

1. `/admin` loads Setup (fresh DB).
2. Setup `luis` / `redspine-pass-123` / `Luis Library` → automatic web login → empty catalog (no stub data).
3. Add `The Left Hand of Darkness` (Ursula K. Le Guin, subtitle) → appears; add `Piranesi` (Susanna Clarke) → both appear.
4. Search `Piranesi` → only Piranesi; keyboard-backspace clear search → both; Refresh keeps both.
5. Sign out → wrong password error → reload → Sign in → both books + `Signed in as luis`; `document.cookie` lacks `redspine_admin`; web storage empty.
6. Direct SQLite check: `works = ['Piranesi', 'The Left Hand of Darkness']`.

```sh
python3 packages/web/scripts/web_real_smoke.py
# ... WEB REAL SMOKE OK
```

Output: `evidence/web-real-smoke.txt`; screenshots `evidence/real-*.png`. This resolves the earlier "stub, not real server binary" gap for the setup/login/catalog/add/search/logout flows. Still open: WebGPU/headed matrix, reload library-name fallback, sync ops/reader UI, a11y mirror completeness.


---

## Library management extension: uploads, imports review, metadata lookup, work detail (2026-12-23)

Extends the real-server Blood WebView without changing the existing setup/login/catalog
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

Run from `redspine/packages/web` with `PATH=<blood-bin>:$PATH`:

```sh
blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
# ok: built redspine_web.web -> web/surface.wasm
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

`web_real_smoke.py` against `<tmp>/redspine-server` (fresh temp DB, Firefox 161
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
   'approved', 'rejected']`; `web_session` rows 2; `document.cookie` lacks `redspine_admin`;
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

---

## Synced reading progress/annotations and work deletion (2026-12-23)

Adds a read-only reading view to Work detail, a two-step `Delete book` action, and a
Catalog continue-reading overview banner, all against real server endpoints through the same
cookie + CSRF outbox bridge. Strict CSP, zero-import wasm and the wasm-only CSRF rule are
unchanged.

### Outcome

- **Work detail reading view (`GET /api/v1/works/{id}/reading`):** opening a work still fetches
  `GET /api/v1/works/{id}` first; on success the model separately queues the reading request
  (so work metadata never depends on reading success). The Work detail screen renders a
  **Reading progress & annotations** card:
  - Per asset: `Asset <id> · <covered> / <total> units · <pct>%`, ranges summary
    (e.g. `[0-302]`), frontier/furthest/max-visited/suggested-finish/coord_version metadata,
    reading state (`status`/`rating`/`notes`, or `unread · rating — · notes: —` when no
    state exists), and latest position by highest `seq` (`page 2 · offset 302 · progression
    428/1000 · reason page_turn · device <id> · seq 1`). Multiple assets are shown separately.
    A work with no reading state/assets shows `No reading progress or annotations yet.`
    and zero progress gracefully.
  - Annotations list: `kind · quote: "<quote>" · note: <note|—> · range: <start-end|none>`
    plus optional chapter; deleted annotations are prefixed `deleted`; conflict copies are
    labelled `Conflict copy of <annotation_id>`. No annotations shows `No annotations yet.`.
  - Reading request failures (including malformed payloads/404/500) are isolated in
    `work_reading_error` and shown inside the card without clearing the loaded work detail;
    401 clears the session as elsewhere.
- **Delete book (`DELETE /api/v1/works/{id}`):** Work detail shows `Delete book`. First click
  arms an in-page confirmation state (`Delete this book...`, `Confirm delete`,
  `Cancel delete`) with no browser `confirm()`; `Cancel delete` clears it; `Confirm delete`
  sends `DELETE /api/v1/works/{id}` with the session cookie and `X-CSRF-Token` (empty body).
  On 204/200 the model clears the work/reading/delete state, returns to Catalog, shows
  `Book deleted`, and refreshes both `GET /api/v1/works?q=` and
  `GET /api/v1/reading/overview`. Errors stay on Work detail with a problem message and
  allow retry; 401 clears the session.
- **Reading overview / Continue reading (`GET /api/v1/reading/overview`):** Catalog load,
  Refresh and navigation fetch the overview in parallel with the catalog works request.
  With progress/position, the banner renders a clickable
  `Continue reading: The Quiet River · 43%` button plus counts
  `1 reading · 0 finished · 0 unread`; with no candidate it shows the counts line only.
  Clicking the button calls `continue_work(id)`, which opens Work detail only if that work
  is present in the currently loaded catalog list (otherwise no-op). Overview errors load
  into an isolated error line and never break the catalog/empty state. Empty entries render
  `0 reading · 0 finished · 0 unread`.
- **Pure model parsing/display helpers:** added parsers for reading assets/positions/states/
  annotations and overview counts/entries (server `range` objects `{start,end}` and legacy
  `[start,end]` pairs both accepted; nullable fields handled; unknown fields ignored), plus
  VM-testable text helpers `progress_percent`, `progress_text`, `ranges_summary`,
  `reading_state_text`, `latest_position`, `position_text`, `annotation_line`,
  `overview_counts_text`, `overview_continue_candidate`, `overview_banner`.
- **Host/UI:** `web.blood` adds the reading/delete catalog UI and handlers only; no new inline
  style/script, no CSP change, `host.js`/`window.js`/other stock files unchanged. Network
  requests use the existing `pumpApi`/outbox bridge (DELETE works with no special host branch).
- **Stub:** `scripts/stub_server.py` gained authenticated
  `GET /api/v1/reading/overview` (unread entries for stub works) so the legacy stub smoke
  still exercises Catalog cleanly; reading/delete flows are verified against the real server.

### Files changed

- `src/model.blood` — `Await.WorkReading/DeleteWork/Overview`; reading/overview structs,
  JSON helpers (`field_bool`, `field_opt_u64`, `field_opt_str`), parsers, paths
  (`work_reading_path`, `reading_overview_path`), display helpers; model state for
  reading/delete/overview/catalog notice; transitions `request_work_reading`, `arm_delete`,
  `cancel_delete`, `confirm_delete`, `continue_work`, `refresh_overview`, handlers
  `on_work_reading`, `on_delete_work`, `on_overview`; work-detail/refresh/catalog/login/
  clear-session integration.
- `src/model_tests.blood` — existing work-detail VM test extended to consume the separate
  reading request; 4 new VM tests (25 total): reading response parsing + display strings
  (object/list ranges, null fields, deleted/conflict annotations), work-detail reading fetch
  and isolated reading errors, overview parsing/banner/continue-work selection/errors and
  Catalog load order, delete confirm/cancel/DELETE-with-CSRF/204 refresh/error/401 reset.
- `src/web.blood` — Catalog overview banner/counts/catalog notice; Work detail reading card
  and two-step delete controls; new messages `DeleteBook`, `ConfirmDelete`, `CancelDelete`,
  `ContinueWork(str)`.
- `scripts/stub_server.py` — overview endpoint only.
- `scripts/web_real_smoke.py` — real pairing/sync push seeding + browser assertions for
  reading progress/annotations/overview + two-step delete flow with fetch-status log and
  SQLite checks.
- `web/surface.wasm` — rebuilt zero-import artifact.
- `evidence/` — updated `web-real-smoke.txt`, `web-smoke.txt` and screenshots
  `real-work-detail-progress.png`, `real-overview-continue.png`,
  `real-work-delete-confirm.png`, `real-work-deleted.png` (plus regenerated prior shots).

### Commands and outputs

Run from `redspine/packages/web` with `PATH=<blood-bin>:$PATH`:

```sh
blood check src
# ok: check

blood test src/model_tests.blood --engine vm
# ok listed=0 picked=25 executed=25 passed=25 failed=0 skipped=0 refused=0

blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
# ok: built redspine_web.web -> web/surface.wasm
# web/surface.wasm = 1,106,097 bytes; parsed sections [1,3,4,5,6,7,9,10,11]; imports = 0

python3 scripts/web_smoke.py
# ... WEB SMOKE OK (unchanged stub flow; overview now returns 0 reading · 0 finished · N unread)
# evidence/web-smoke.txt

python3 scripts/web_real_smoke.py
# ... WEB REAL SMOKE OK
# evidence/web-real-smoke.txt; evidence/real-*.png
```

`web_real_smoke.py` against `<tmp>/redspine-server` (fresh temp DB, Firefox 161
headless/Marionette) extends the prior flows with:

1. After approving `mini.epub` as new work **The Quiet River** (work_id/asset_id from the
   approval notice), Python logs in over HTTP, creates a pairing code
   (`POST /api/v1/devices/pairing-codes` with cookie + CSRF), pairs a device
   (`POST /api/v1/auth/pair`), gets `log_epoch` from `GET /api/v1/sync/status` with Bearer,
   and pushes 4 ops via `POST /api/v1/sync/ops`: `position.update` (epub_flow, page 2,
   global_offset 302, progression_milli 428, reason page_turn), `read.evidence`
   (`[[0,302]]`, source page_view), `annotation.create` (highlight, range `[0,50]`, quote
   `The river ran quietly`, note `Opening line`, chapter `Chapter One`), and
   `reading_state.patch` (status `reading`, rating 4, notes `Bookmark at page 2`). All 4
   accepted; direct `GET /works/{id}/reading` verifies asset coord_total 704, covered_units
   302, ranges/position/state/annotation; `GET /reading/overview` verifies entry Quiet River
   302/704, reading, annotation_count 1, resume page 2/progression 428.
2. Browser Catalog refresh: waits for title+authors, overview button
   `Continue reading: The Quiet River · 43%` and `1 reading · 0 finished`; screenshot
   `real-overview-continue.png`; clicks the continue-reading button.
3. Work detail: waits for asset 704 units/epub_text_v1, 3076 bytes/mini.epub, and reading
   text `302 / 704 units · 43%`, `[0-302]`, `Status: reading · rating 4 · notes: Bookmark
   at page 2`, `page 2`, `offset 302`, `progression 428/1000`, annotation
   `highlight · quote: "The river ran quietly" · note: Opening line · range: 0-50`;
   screenshots `real-work-detail.png` and `real-work-detail-progress.png`; returns to
   Catalog and confirms overview persists.
4. Later, after the existing duplicate/second/third import flows, opens Piranesi Work detail
   and checks two-step delete: `Delete book` -> confirm state (no DELETE sent), screenshot
   `real-work-delete-confirm.png`, `Cancel delete` -> back to single button, re-arm,
   `Confirm delete`. Browser fetch log records exactly one DELETE
   `/api/v1/works/<piranesi_id>` with status **204** and X-CSRF-Token, followed by GET
   `/works?q=` 200 and GET `/reading/overview` 200. Catalog shows `Book deleted`, Piranesi
   gone, Quiet River/Left Hand present, screenshot `real-work-deleted.png`; clicking
   Refresh keeps Piranesi gone.
5. SQLite: active works = `['The Left Hand of Darkness', 'The Quiet River']`; all works still
   contain Piranesi with `deleted_at` set and revision 2; `catalog_log` has
   `('work', piranesi_id, 'delete', 2)`; Quiet River still has its two ready assets
   (`mini.epub` 704 units, `second.epub` 96 units), authors unchanged; staged import states
   `['approved', 'duplicate', 'approved', 'rejected']`; main Quiet River flow intact.

### Artifact sizes and hashes (updated)

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `web/surface.wasm` | 1,106,097 | `d8970c4200b4dbe2ff73a667edef2ff553bf76c2eb7c3d0aaa96b8d23f6f7b56` |
| `web/index.html` | 1,241 | `f92b9fc16d0190b8e5476ca98718a8bf80cf4263321cd11e2823d89cf80c9128` |
| `web/host.js` | 59,728 | `b3e9949905f4ece7f8ab758aa3279ebbf643223adc107dd2b24628ac78b282e5` |
| `web/window.js` | 14,874 | `c12c4f347e3a9b65adf6732daf1067b9027bf0571650c847f2ac710e7c754bcc` |
| `web/admin.css` | 2,942 | `3833f1e023f0bd9858ed732b1311a8f07c75cb81ce6c9c1070af8a0c28d7f014` |
| `web/render.js` | 42,721 | `49a528fb335730ca6138e5d201559971ad2c207d2b3d0b02bfd3fbfe9c772f6e` |
| `web/abi.js` | 4,138 | `ff47e49d6c031cc4cb4e78885b7e9fc6a2dcb57ceb7acba3bfd9a8fffb0c5517` |
| `web/editor.js` | 7,425 | `4d91aab651ea47ae55c2888cb21154d05db535785e6ea256674937c2bc4b0cd3` |
| `web/trap.js` | 1,241 | `b15b8615350ac233ab4683d7dc1cffe09e19bb938b9bd2dbac726eed774de260` |
| `web/ui.wgsl` | 34,210 | `ca6fe22d75da5661a29075faae152e68fc44f506eb202bf587656900af1635c7` |
| Web bundle total | 1,274,617 | — |

`host.js`, `window.js`, `admin.css`, `index.html`, `render.js`, `abi.js`, `editor.js`,
`trap.js`, `ui.wgsl` are unchanged in this step; only `surface.wasm` plus Blood/Python
sources and evidence changed.

### Limitations / gaps

- **Reading view is read-only:** the admin lists reading state/progress/positions and
  annotations, but there is no web reader, no highlight/note creation/editing/deletion UI
  and no web-originated sync ops; the real smoke seeds reading state from a Python-paired
  device using the sync API. Annotations show kind/quote/note/range/chapter/deleted/conflict
  label as text only (no jump-to-passage, filter, sort, pagination or conflict-resolution UI);
  multiple device positions are summarised by the highest `seq`, not listed per device.
  Reading states are shown per matching asset; orphan states are not specially surfaced.
- **Delete has no undo/restore:** `Delete book` soft-deletes on the server (work/editions/
  copies/assets + catalog delete event, per server behaviour) and returns to Catalog with a
  notice; there is no trash view, restore UI, undo toast, or hard-delete; deleting a work
  with active assets is server-side covered but the real smoke exercises deleting the
  asset-less second work `Piranesi` while leaving Quiet River assets intact. Pending outbox
  capacity remains 2 requests; errors keep Work detail open for retry.
- **Overview/Continue reading scope:** one compact server overview per work (latest ready
  asset chosen by the server); banner shows the first candidate by `resume_seq`, then
  covered progress, then `reading` status; clicking only opens a work present in the
  currently loaded catalog list (does not clear an active search or fetch a missing work).
  Counts reflect the overview response; loading/error states are isolated lines.
- **Stub coverage:** `scripts/stub_server.py` now also serves `GET /api/v1/reading/overview`
  but not `/works/{id}/reading` or `DELETE /works/{id}`; reading/delete flows are verified
  against the real server via `scripts/web_real_smoke.py`. Running the bundle against the
  standalone stub shows the Catalog overview only; opening details/delete there would hit
  stub 404s.
- **Renderer/a11y/network:** headless Firefox Canvas 2D only; WebGPU/headed platforms not
  exercised; static text remains mirrored to hidden `#screen-text` for observability, not a
  full screen-reader audit; screenshots show Canvas 2D. Real smoke still needs external
  OpenLibrary egress for the metadata lookup step; CSP remains strict with external
  `admin.css`/`host.js` and zero wasm imports.

## Extension — Devices & pairing screen (2026-12-23)

- **Devices screen:** new WebView nav tab (`Devices`) with a **Pair a reader** panel
  (Create pairing code → shows the 8-character code, expiry, QR payload and instructions)
  and a **Paired devices** list (name/platform/created/last seen/revoked) with **Revoke
  device** actions. Uses existing `POST /api/v1/devices/pairing-codes`, `GET /api/v1/devices`,
  `DELETE /api/v1/devices/{id}` with CSRF; 401 clears the session; errors keep the screen
  retryable.
- **Model/tests:** `Screen.Devices`, `Await.Devices/PairingCode/RevokeDevice`,
  `parse_pairing_code`, `parse_devices`, `enter_devices`, `refresh_devices`,
  `create_pairing_code`, `revoke_device`, response handlers and session cleanup; new VM test
  covers list/create/revoke/error/401 flows (**26/26** VM tests).
- **Real browser smoke:** `scripts/web_real_smoke.py` now clicks Devices, verifies the seeded
  `smoke-reader` device, creates a pairing code (DB `pairing_code` rows 1→2), and revokes the
  device (DB revoked row ≥1); `WEB REAL SMOKE OK`. Wasm **1,127,128 B**; screenshots
  `evidence/real-devices.png`, `real-pairing-code.png`, `real-device-revoked.png`.

## Extension — Metadata sources & Jobs screen (2026-12-23)

- **Work detail metadata panel:** loads `GET /api/v1/works/{id}/metadata` alongside reading progress; shows each field (current value, locked / needs review), provenance-tagged claims with decoded value + confidence, **Accept claim**, **Lock current value / Unlock field**, optional ISBN input and **Re-enrich from providers** (`POST /works/{id}/metadata/enrich`), with notices/errors and 401 session cleanup. Enrich/accept reload work detail so title/authors updates appear immediately.
- **Jobs screen:** new nav tab (`Jobs`) lists jobs from `GET /api/v1/jobs?limit=100` (kind, state, attempts/max, progress, dedupe key, payload/result/error), **Run queued jobs** (`POST /jobs/run`), **Cancel job** for queued/running/waiting jobs, **Retry job** for failed/canceled jobs; busy/error/notice states and refresh after actions.
- **Model/tests:** `Screen.Jobs`, `Await.WorkMetadata/MetadataEnrich/MetadataAccept/MetadataLock/JobsList/JobCancel/JobRetry/JobsRun`, claim/review/job parsers, paths/body builders, request/response handlers and session cleanup; new VM tests cover parsing, contract bodies, metadata actions/errors and jobs run/retry/cancel/401 (**30/30** VM tests).
- **Real browser smoke:** `scripts/web_real_smoke.py` (offline mode sets `REDSPINE_METADATA_FIXTURE=1`) now locks/unlocks a metadata field, re-enriches Quiet River with ISBN 9780441013593, verifies `Dune — provider:fixture (90%)` claims and Accept button, then opens Jobs and verifies `metadata.enrich · succeeded · attempt 1/3 · 100%`; screenshots `evidence/real-metadata-sources.png`, `evidence/real-jobs.png`; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,318,728 B**, SHA-256 `14f7e7f1f47a2ef849bc18067131759c182bc3acd5678ca416177125e804f70d`. Offline gate `scripts/verify-m2.sh` → **PASS=17 FAIL=0**.
- **Limits:** metadata UI is single-work only (no bulk enrich); Accept claim buttons all share the same label; no pagination/filter controls on Jobs (server supports `state`/`limit`); no live progress polling (Refresh/Run required).

## Extension — Grimmory/BookOrbit-inspired admin shell + dashboard (2026-12-23)

- **Inspiration review:** looked at Grimmory (sidebar layout PR #3448, Dashboard scrollers, grid/table book browser) and BookOrbit (dashboard stat cards + Continue Reading/Recently Added shelves, book-detail metadata/reading panels). Borrowed the persistent sidebar, Home dashboard with stat cards and shelves, cover-card library grid, and focused right/below add flow; kept Redspine's own Work/Edition/Copy/Asset and metadata provenance model.
- **App shell:** persistent left sidebar with Redspine brand mark, nav (Home, Library, Imports, Jobs, Devices; active item highlighted), and bottom user card (signed-in user/role, library/server, Refresh, Sign out). Main area has a topbar with screen title and viewing label; wider 1180px surface in `admin.css` with darker theme and bordered cards.
- **Home dashboard (new default after login):** greeting hero, 4 stat cards (Books, Reading, Finished, Unread), quick actions (Add a book, Upload a file, Pair a reader, View jobs), Continue reading cards with progress/status/annotation count and continue buttons, and a Recently added cover grid (colored cover placeholders with initials, title/authors, Details). Empty-library state offers Add/Upload actions.
- **Library:** search toolbar + 2-column cover-card grid (cover placeholder, title/subtitle/authors/revision, Details) + full-width Add book panel with metadata lookup and form; empty state card. Setup/Login/Boot use centered auth cards with brand mark; all text fields use a consistent dark field style.
- **Model/tests:** `Screen.Dashboard`, `enter_dashboard`, dashboard-aware `refresh_works/refresh_overview/continue_work`, login lands on Dashboard and triggers overview after works; `Msg.GotoDashboard`; VM tests **30/30**.
- **Real browser smoke:** updated for Dashboard landing + Library nav; `WEB REAL SMOKE OK` (dashboard empty state, library grid/add/search/refresh, re-login dashboard, imports/upload/approve/reject, work detail reading + metadata lock/unlock + fixture re-enrich, Jobs, Devices pairing/revoke, delete). New screenshot `evidence/real-dashboard-empty.png`; refreshed `real-catalog.png`, `real-work-detail.png`, `real-imports-empty.png` etc.
- **Artifact:** `web/surface.wasm` **1,375,569 B**, SHA-256 `59a51a60fc0251ff8a8f3062f2160eb4a4785e5efdcaf30fe14c53945b684912`.
- **Limits:** cover placeholders only (no real cover image pipeline yet); fixed sidebar width/desktop-first layout; no dashboard customization/reordering; no grid/table toggle or cover-size control; dashboard does not yet show pending import/job counts.

## Extension — real cover images in Library and Dashboard (2026-12-23)

- **Model:** `Work`/`WorkInfo` parse `cover_image_id`/`cover_url`; VM tests cover parsing (**30/30**).
- **Rendering:** card cover frames reserve a 180×250 poster area. When `cover_url` is present the wasm view emits an external-image node; a new `api_covers` export maps slot→URL, `window.js` decodes image rect/clip instances, and `host.js` syncs a pointer-transparent `#covers` DOM `<img>` layer (clipped on scroll, removed when off-screen) styled by `admin.css`. Cards without covers keep the colored initial placeholder.
- **Library add panel:** now toggleable from the toolbar (`Add a book`/`Hide add panel`), opens automatically for an empty library, closes after adding a book, and Dashboard quick actions open it directly; covers and controls stay visible without permanently occupying the page.
- **Real browser smoke:** offline fixture re-enrich stores the cover; smoke waits for loaded cover images on Library and Dashboard, logs URL/natural 180×260 image, and saves `evidence/real-library-cover.png` and `evidence/real-dashboard.png`; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,383,938 B**, SHA-256 `c3a28c90182d98a0755accfa0c75b501e36dc0899be4223c88531fb01697e923`. Offline gate **PASS=17 FAIL=0**.
- **Limits:** DOM image layer is Web-host specific (Android cover display not wired yet); no cover size variants, lazy placeholder shimmer, broken-image fallback text, user upload/remove/replace, or cover editing UI in work detail.

## Extension — interactive cover management on work detail (2026-12-23)

- **Cover panel:** work detail now shows the current cover preview (external slot 64 via the DOM cover layer), a Cover URL input, and **Replace cover**, **Fetch cover from providers**, **Remove cover** actions with busy/error/success states. Replace posts an allowlisted URL, provider fetch uses the work title/author lookup, remove deletes the selection; responses update the WorkDetail immediately.
- **Model/tests:** `Await.WorkCoverReplace/WorkCoverRemove`, `work_cover_path/cover_url_body/cover_provider_body`, `replace_work_cover_from_url/fetch_work_cover_from_provider/remove_work_cover`, response/error/401 handlers and resets; VM tests **31/31** (new cover management test).
- **Real browser smoke:** after fixture provider enrich the smoke removes the work cover (preview disappears), replaces it from `fixture://dune-cover` (preview returns, screenshot `evidence/real-work-cover-replaced.png`), removes again, fetches from providers, and verifies the cover returns before Library/Dashboard cover checks; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,396,037 B**, SHA-256 `9c928ca854748011c6dd07dee691d512f64391283cf97a0b0b9de56e5af09ec6`.
- **Limits:** cover URL must be allowlisted (or fixture mode); no local file picker binary upload, cropping/resize variants, or undo history; cover panel sits below reading progress on work detail so it is scrolled into view.

## Extension — background ingest job state and auto-approve toggle (2026-12-23)

- **Upload flow:** upload panel has **Auto-approve: off/on**; when on the upload request carries `{"auto_approve":true}` in the complete body. `host.js` sends the JSON body and, if completion returns `awaiting_analysis`, polls `GET /api/v1/imports/{id}` for up to ~20 s until the state leaves `awaiting_analysis`, then delivers the terminal result to wasm. Notices cover `Uploaded — analysis queued` and `Uploaded — auto-approved`.
- **Import job display:** `ImportDetail` parses `job_id/job_state/job_error/job_progress`; import list rows and import detail show `Analysis job: <state> · <progress>%` (plus error/id where present), and `awaiting_analysis` gets a queued-analysis explanation instead of a generic read-only note.
- **Model/tests:** `Model.auto_approve_uploads`, `Msg.ToggleAutoApprove`, `Model.toggle_auto_approve`, `CompleteResult.job_id`; VM test covers toggling and request body, awaiting_analysis response + follow-up detail/list requests, job field parsing and auto-approved notice (**32/32** VM tests).
- **Real browser smoke:** toggles auto-approve off→on→off, uploads `mini.epub`, waits for `Analysis job: succeeded` on import detail, and verifies `ingest.analyze` appears on the Jobs screen; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,405,464 B**, SHA-256 `1e9994fbb139fc71de5bdbcc59205e65463afbd3fda588844d1142919c1d2245`.
- **Limits:** bounded polling (~20 s) then manual Refresh; no push progress stream; auto-approve toggle is per-upload (not persisted); no bulk import actions.

## Extension — local cover image upload (2026-12-23)

- **Top-bar cover picker:** `index.html` adds a **Cover image** file input (`#cover-file`, PNG/JPEG/WebP) with `#cover-file-name` label; `host.js` syncs the label and handles the new `COVER_UPLOAD` bridge method by POSTing the selected file bytes (max 2 MB) to the request path with CSRF header and file Content-Type, then delivering the response to wasm.
- **Work detail Cover panel:** new **Upload cover file** button calling `Model.upload_work_cover_file` (`COVER_UPLOAD`, `Await.WorkCoverUpload`); success shows `Cover uploaded` and refreshes the preview from the returned `WorkDetail`; errors appear inline.
- **Tests:** VM cover management test extended with upload request fields, success notice/detail refresh and invalid-image error (**32/32** total VM tests). Real-browser smoke picks a 1×1 PNG via `#cover-file`, uploads it, waits for `Cover uploaded`, verifies the preview image src changes to the new stored cover and saves `evidence/real-work-cover-uploaded.png`; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,406,659 B**, SHA-256 `4163df92174e8186f074b3448b2331ca57fb13348cb8269cf7614905c52164ce`.
- **Limits:** no client-side resize/crop or size variants; separate top-bar picker instead of a native picker from the panel button; old image rows/blobs remain after replacement.

## Extension — manual work metadata edit (2026-12-23)

- **Work edit form:** work detail now includes an **Edit work metadata** card after Reading progress with **Work title**, **Work subtitle** and **Work authors** fields and **Save work metadata**. Fields are populated from the loaded `WorkDetail`; saving sends `PATCH /api/v1/works/{id}` with CSRF, validates non-empty title/authors, shows inline errors, updates the detail from the response, shows `Work metadata saved` and refreshes the Metadata sources panel.
- **Model/tests:** `work_patch_body`, `Model.save_work_edit`, `Await.SaveWork`, `Msg.EditWorkTitle/Subtitle/Authors`, `Msg.SaveWorkEdit`, edit field state + reset on open; VM test covers field population, validation, PATCH body/CSRF/kind, response/notice/detail update, metadata refresh and 422 error (**33/33** VM tests).
- **Real browser smoke:** edits `Work subtitle` to `River Edition`, saves, waits for `Work metadata saved`, verifies the detail/fields and saves `evidence/real-work-metadata-edit.png`; the existing reading progress/annotation assertions, cover management, metadata lock/enrich, imports, devices and delete checks still pass; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,415,523 B**, SHA-256 `db1c9669c63049911d4a515add657c83b002aed11b714ca722719cde0cd0c1ff`.
- **Limits:** description is not editable here; editions/copies/assets remain read-only; no per-field dirty tracking or revision conflict check.

## Extension — physical copy add and edit (2026-12-23)

- **Model/parsers:** `DetailCopy` parses `notes`; helpers `work_copies_path`, `copy_path`, `add_copy_body` (hardcover binding) and `copy_edit_body` (ownership_status, condition, location, notes); `Await.AddCopy`/`SaveCopy`, `Msg.AddPhysicalCopy`/`SelectCopy(...)`/`CopyOwnershipChanged`/`CopyConditionChanged`/`CopyLocationChanged`/`CopyNotesChanged`/`SaveCopyEdit`/`CancelCopyEdit`; `Model.add_physical_copy`, `select_copy`, `cancel_copy_edit`, `save_copy_edit`; response handler updates `WorkDetail` with `Physical copy added`/`Copy updated` notices or inline errors and clears session on 401.
- **UI:** work detail lists copy notes, adds **Add physical copy** (with busy/error/notice), and for physical copies an **Edit copy** action opening inline **Copy location/Ownership/Condition/Notes** fields with **Save copy**/**Cancel copy edit**.
- **Tests:** VM test covers notes parsing, paths/body builders, select/edit/save request fields, response detail update/notices, add physical copy request/response, 422 error and cancel (**34/34** VM tests). Real-browser smoke adds a physical copy, edits it to `lent`/`fair`/`Shelf C`/`Borrowed by Sam`, verifies the rendered copy line and `Copy notes: Borrowed by Sam` and saves `evidence/real-work-copy-edited.png`; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,434,573 B**, SHA-256 `44356110fc768ed3525884b3e2083497159bdbd51cc010f8426f08df06a89b4a`.
- **Limits:** Web form edits physical copies only and always adds a hardcover edition; no edition/binding choice, copy delete, price/acquired/lent-to fields yet.

## Extension — borrower tracking on copies (2026-12-23)

- **Model/UI:** `DetailCopy` parses `lent_to`; copy line appends `· lent to <name>`; inline **Copy lent to** field added to the physical copy edit form (`Msg.CopyLentToChanged`, `Model.copy_edit_lent_to`, included in `copy_edit_body`, prefilled by `SelectCopy` and cleared by cancel/open). VM copy test asserts the PATCH `lent_to` field, response parsing and cancel reset (**34/34**).
- **Real browser smoke:** fills `Copy lent to` = `Sam` alongside location/ownership/condition/notes, saves, and asserts the copy line contains `lent to Sam` plus `Copy notes: Borrowed by Sam`; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,437,812 B**, SHA-256 `1c8a10f08ea4365fafa5e2575d1c405a27384beaf08f946e89bed9f15ef77547`.
- **Limits:** free-text borrower only; no due date/history/contacts; Web-only editing.

## Extension — IRC acquisition UI in Imports and Jobs (2026-12-23)

- **Model:** `AcqRequest` + parsers (`parse_acq_request`, `parse_single_acq`, `parse_acq_list`), paths/body builders (`acquisitions_path`, `acquisition_request_path`, `acquisition_body`), `Await.AcqList/AcqCreate/AcqCancel/AcqRetry`, `Msg.AcqQueryChanged/AcqAuthorChanged/SubmitAcq/RefreshAcquisitions/CancelAcquisition/RetryAcquisition`, model fields and `refresh_acquisitions`, `submit_acquisition`, `cancel_acquisition`, `retry_acquisition`; handlers cover 201 queue notice/list replacement, cancel/retry notices with refresh, 503 config errors and 401 session reset.
- **UI:** Imports screen adds a "Request a book via IRC" panel with Search query, Author (optional), Request acquisition, Refresh acquisition requests, action/list errors and notices, and a request list showing state, host/channel, selected result metadata, filename/size, import id, **View import**, **Cancel request** and **Retry request**. Jobs screen already renders `acquire.irc` jobs.
- **Tests:** VM test covers paths/body, list/parse, validation, POST/CSRF/kind, 201 notice, cancel/retry POSTs and refresh requests, 503 error and 401 reset (**35/35**). Real-browser smoke starts `mock_irc_tls.py`, sets the server IRC env, queues a request from the Imports UI, refreshes to `import_queued`, verifies `Selected: The Quiet River — Test Author · epub`, opens the staged import (`The Quiet River.epub`) and checks Jobs shows succeeded `acquire.irc`; mock ends `MOCK_OK`; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,463,274 B**, SHA-256 `33928ab58e860ebfea6c4f477e53fd2ed0211bbf18c2eb50c66a4061dc7eb999`.
- **Limits:** UI list has no pagination/result picker; acquisition panel is separate from Jobs; no auto-refresh polling (Refresh acquisition requests button); no IRC credential configuration UI (env-only).

## Extension — Google Books provider evidence in Web metadata UI (2026-12-23)

- **Lookup/claims UI:** existing candidate meta renders `source` (now shows `googlebooks`) and metadata sources render provider claims with `provider:googlebooks` alongside `provider:fixture`/`provider:openlibrary`.
- **Tests:** VM metadata parser test covers Google Books candidate fields (`source`, `source_ref`, subtitle, publisher, ISBN, cover URL) → **36/36** VM tests. Real-browser smoke (offline mode sets `REDSPINE_GOOGLEBOOKS_FIXTURE=1`) re-enriches a work, waits for `provider:googlebooks`, verifies the Google `Deluxe Edition` subtitle claim alongside fixture claims, saves `evidence/real-metadata-sources.png`, and logs the Google Books panel check; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` unchanged **1,463,274 B**, SHA-256 `33928ab58e860ebfea6c4f477e53fd2ed0211bbf18c2eb50c66a4061dc7eb999`.
- **Limits:** provider choice is automatic (both queried, OpenLibrary first); no per-provider toggle or priority UI yet; Google cover thumbnails are fetched only for allowlisted `books.google.com/books/content` URLs.

## Extension — cover thumbnail/large variants in WebView (2026-12-23)

- **Model:** `Work` and `WorkInfo` parse `cover_thumb_url` and `cover_large_url`; `parse_work`/`parse_work_info` default missing fields to empty for compatibility.
- **Rendering:** `api_covers` maps Library/Dashboard card slots to `cover_thumb_url` (fallback `cover_url`) and the work-detail preview slot 64 to `cover_large_url` (fallback `cover_url`).
- **Tests:** VM test verifies variant URL parsing and legacy fallback (**37/37**). Real-browser smoke asserts work-detail preview uses `?variant=large` through provider fetch and local upload, Library and Dashboard cards load `?variant=thumb` images with non-zero natural dimensions, and refreshes the cover screenshots; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,464,746 B**, SHA-256 `78ee663dacf336d38b4fb8855c044240146e1a9016a8536b35acd2f32d798a9e`.
- **Limits:** no `srcset` negotiation and only thumb/large JPEG variants; browser still receives explicit variant URLs.

## Extension — Devices sync log stats and compact action (2026-12-23)

- **Model:** `SyncArchiveInfo`/`SyncCompactResult` + `parse_sync_archive`/`parse_sync_compact`; `Await.SyncArchive`/`SyncCompact`; `Model.refresh_sync_archive`/`compact_sync`; `enter_devices` resets and queues devices + archive; `on_sync_archive`/`on_sync_compact` handle 200 parsing, compaction notice + automatic archive refresh, 422 errors and 401 session reset; `clear_session` resets sync fields.
- **UI:** Devices screen adds a **Reading sync log** panel showing personal/snapshot/retained sequence, active/archived op counts, archive/state byte sizes and archived range, plus **Compact sync log** with busy state and result notice.
- **Tests:** VM tests **38/38** (existing devices test drains archive request; new test covers archive parsing/state, compact POST body/CSRF/kind, notice + refresh, 422 error, malformed response and 401 reset). Real-browser smoke compacts the seeded sync log from Devices, waits for `Sync log compacted through seq 4 — 4 ops archived` and `Active 0`, checks SQLite `sync_archive=4`, `sync_op=0`, `snapshot_seq=4`, `min_retained_seq=5`, saves `evidence/real-sync-compacted.png`; `WEB REAL SMOKE OK`.
- **Artifact:** `web/surface.wasm` **1,481,224 B**, SHA-256 `e5a94fc0884b3c55578ae3a988b65f2b0f327ea0eaa17e074628afc57c4d265d`.
- **Limits:** panel shows stats/compacts only (no archived-op row list, TTL/scheduling or archive pruning); refresh still requires Devices navigation/button.

## Extension — Modern responsive WebView refresh + visual-review pass (2026-12-23)

- **Shell/design:** cool-navy palette with crimson/gold accents, slim status-only header with emerald/amber/red `data-state` dot, contextual compact file toolbar (labeled field, custom Choose button, format hint, single filename line) for Imports/Work, skip link and focus-visible polish, clamped surface height, scroll fade cues and cover framing; system fonts only.
- **Host JS:** screen metadata sync (`body[data-screen]`, title, nav `aria-current`, `redspine:screenchange`), cover load/error/fallback lifecycle, skip-link focus, drag/drop, online/offline, `window.RedspineAdmin`; file inputs reset and clear labels after uploads.
- **Blood UI:** auth lockup and masked password fields (`mask_secret`/`secret_edit`), Redspine login subtitle; dashboard KPI reconciliation, real cover art in Continue reading, `1 annotation`, `Resume reading`, 2-card Recently added cap below 1100 px; catalog inline reconciled counts, labeled lookup fields, humanized provider names, equal cards and brightened `View details`; Imports staged list first with semantic state pills, collapsed review panel, pill Auto-approve toggle, IRC acquisition with `Open staged import`; Jobs humanized kind + target/timestamp subtitle, semantic pills, attempts only when retried; Devices sync wording and readable UTC times; Work detail cover panel with monogram fallback, `Apply cover URL`, nested Add physical copy, humanized metadata fields/claims with right-aligned actions and locked-field explanation; raw IDs/SHA/coordinates/payload dumps removed; friendly progress `43% read · 302 of 704`.
- **Visual review:** four Antigravity / Gemini Helium rounds (conversation `30af1bf2-77c8-4f1e-a9a1-c6ebcb4acc15`), final verdict **PASS**; blockers fixed included shrink-to-fit text, palette mismatch, contextual toolbar labelling, counts/stale notices, plaintext passwords, lookup labels and Home cover/sliver.
- **Smoke compatibility:** `web_smoke.click` scrolls DOM targets into view; `web_real_smoke` supports indexed controls, waits for candidate text before scroll, verifies approval IDs from SQLite, exercises masked setup/login, and uses updated intentional labels/state text; refreshed screenshots under `evidence/`.
- **Verification:** `blood check .` OK; VM tests **39/39** (new password-mask/secret-edit test); real Firefox smoke `WEB REAL SMOKE OK` in public and offline fixture modes; offline gate **20/20**, full gate **23/23**.
- **Artifact:** `web/surface.wasm` **1,493,116 B**, SHA-256 `9186fd62d0aae5efd3079611fff37eea31248374e6ea63f6d7a55feb6f9d357b`.
- **Limits:** dark theme only; canvas scrolls inside clamped surface with fade cues; Blood field API lacks placeholders (persistent labels used); external provider candidate covers use initial tiles until accepted.

## Extension — Upstream pkg/ui/web host + Redspine browser bridge (M65, 2027-01-01)

- **Host restored to upstream:** `web/host.js` is the unmodified Blood v0.0.29 `pkg/ui/web/js/host.js` (1,412 lines) plus a six-line Redspine seam (`#redspine-admin-css` style skip, `/admin/surface.wasm` path, `__redspineHost` `attach`/`frame`/`detach` callbacks); total **1,417 lines** versus the previous **2,680-line** fork. Upstream owns rendering, accessibility mirroring, focus/keyboard/touch/scroll, live regions and offscreen parking; old nav-drawer/skip-link/DOM-link/frameDigest/momentum-scroll/polish code is gone.
- **Bridge module:** new `web/bridge.js` (**599 lines**) owns API `fetch` pump + `apiDeliver` redraw, chunked/cover uploads with progress/cancel, drag/drop file assignment, `#covers` DOM image layer from `ui.covers()`+`imageInstances`, `#screen-text` mirror, shell metadata/history/Back, Cmd/Ctrl+K, online and pointer-cursor polish. `index.html` loads `bridge.js` before `host.js`.
- **Window/editor baseline:** `window.js` is upstream v0.0.29 + Redspine `readImages`/`apiPoll`/`apiDeliver`/`uploadProgress`/`uploadCancelled`/`screen`/`covers` extensions (**403 lines**); `editor.js` is upstream v0.0.29 + the 8-line selection-preservation fix (**193 lines**); `abi.js`/`trap.js` are upstream; `render.js` unchanged in this pass (font roles/overflow follow-up).
- **Verification:** `REDSPINE_SERVER_BIN=/tmp/redspine-server python3 scripts/web_real_smoke.py` → `WEB REAL SMOKE OK`; full offline gate **PASS=24 FAIL=0**. No Blood/wasm change: `surface.wasm` unchanged **4,634,675 B**, APK unchanged **0.2.215**. Details: [M65](../../docs/measurements/M65-upstream-web-host.md).
