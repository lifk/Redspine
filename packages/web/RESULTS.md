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
