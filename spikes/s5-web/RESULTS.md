# S5 — Blood Web admin host spike (Blood v0.0.19)

Date: 2026-12-22  
Directory: `sanguine/spikes/s5-web/`  
Compiler: `/tmp/opencode/blood-bin/v0.0.19/blood` (Blood v0.0.19, commit `2d107f137191b2c89b36998034017627a48fbf34`)  
Reference source: `/tmp/opencode/blood-src` (tag v0.0.19)

## Outcome

- **Primary path (`pkg/ui` + `ui.web` wasm browser app): WORKS.**
  A Blood UI app (`spike_web`, entry `spike_web.web`) with login form, text fields, state update and
  catalog placeholder compiles to wasm32 with the stock v0.0.19 compiler and runs in Firefox 161.0
  headless against the zero-npm `pkg/ui/web/js` browser host. The full flow (type Username/Password
  -> pointer click Sign in -> catalog + Sign out -> pointer click Sign out -> login with Username
  preserved) was verified through the real browser DOM/pointer path.
- **Server-rendered fallback (Blood `pkg/http`): WORKS.**
  `fallback/` is an isolated Blood package (`spike_web_fallback`) that serves a login form,
  HttpOnly/SameSite=Strict session cookie + CSRF token, catalog page, logout, same-origin CSS and
  minimal progressive JS, with strict CSP and security headers. Verified over loopback HTTP with a
  Python script covering CSRF rejection, wrong password, valid login, session rotation, logout,
  post-logout session rejection and static assets.
- **Recommendation:** keep `pkg/ui + ui.web` as the primary admin UI for M2+, and keep the
  server-rendered `pkg/http` page as the documented progressive/fallback path (it already works and
  is cheap). Before production, close the gaps listed under Limitations: real-WebGPU browser smoke,
  static-text accessibility exposure, keyboard/IME matrix, serving the bundle with CSP headers from
  the server (not only a `<meta>` tag), typed API/CSRF-in-memory client, and hardening of the
  fallback auth/session store.

## Layout

```
spikes/s5-web/
├── package.blood                 # spike_web: ui + ui.web (wasm browser app)
├── package.lock                  # 8 locked deps from Blood v0.0.19
├── src/web.blood                 # Model/Msg/login+catalog UI + wasm exports (open_surface, ...)
├── src/web_tests.blood           # pure-logic tests (3)
├── web/                          # static bundle served at /admin
│   ├── index.html                # host markup + meta CSP (authored for this spike)
│   ├── surface.wasm              # built from spike_web.web
│   ├── abi.js / trap.js / host.js / window.js / render.js / editor.js
│   │                             # copied verbatim from pkg/ui/web/js (v0.0.19)
│   └── ui.wgsl                   # copied from pkg/ui/linux/shaders.wgsl.inc (WebGPU path)
├── fallback/                     # isolated nested package spike_web_fallback (http only)
│   ├── package.blood / package.lock
│   ├── main.blood                # pkg/http Exchange server + HTML/CSS/JS + session/CSRF logic
│   ├── fallback_tests.blood      # pure-logic tests (5)
│   └── sanguine-admin-fallback   # native binary
├── scripts/web_smoke.py          # python3 + headless Firefox (Marionette) browser smoke
├── scripts/fallback_smoke.py     # python3 HTTP smoke
├── evidence/web-login.png, web-catalog.png, web-smoke.txt, fallback-smoke.txt
└── RESULTS.md
```

`fallback/` is a separate nested package so the fallback binary does not link `pkg/ui`'s Linux C
host; see Limitations for the native `pkg/ui` C/asm issue.

## Commands, outputs and timings

All commands were run from `/home/luis/Projects/sanguine/spikes/s5-web` with
`PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH`.

### Primary: wasm app build and checks

```sh
rm -rf .blood/store-main
blood build spike_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm
# ok: built spike_web.web -> web/surface.wasm
# wasm_exit=0 wasm_ms=2044   (cold after removing store-main; .blood/pkgs cache present)

blood check
# ok: check

blood test --engine vm
# ok listed=0 picked=3 executed=3 passed=3 failed=0 skipped=0 refused=0
```

Why `--engine vm`: `blood test` on this package normally links the fetched `pkg/ui` Linux C shell,
and Blood v0.0.19 compiles fetched-package C sources with `-fno-gnu-inline-asm`, which rejects
`pkg/ui/linux/shell_linux.c` on this machine (clang 23.1.5):

```text
shell_linux.c:12:1: error: GNU-style inline assembly is disabled
   12 | UI_LINUX_DEP_LIB("wayland-client");
```

Without the C host, `blood test --engine vm` executes the 3 pure-logic tests cleanly. A
`BLOOD_CC` wrapper that strips those asm flags gets past C compilation but then hits a linker TLS
mismatch (`__blood_heap_allocs: TLS definition ... mismatches non-TLS reference` in libblood_std),
so native `pkg/ui` test binaries are not usable on this toolchain; this does not affect the wasm
build or browser execution.

### Primary: browser smoke (Firefox 161.0 headless, no Node/selenium)

```sh
python3 -m http.server 8765 --bind 127.0.0.1   # serve web/
# Browser: Firefox 161.0 --headless --marionette (python3 stdlib socket client)
python3 scripts/web_smoke.py
```

Output (`evidence/web-smoke.txt`):

```text
initial: {'status': 'Blood / Wasm / Canvas 2D', 'errorHidden': True, 'controls': ['input:Username=', 'input:Password=', 'button:Sign in='], 'labelsBytes': 18062}
after pointer Sign in: {'status': 'Blood / Wasm / Canvas 2D', 'errorHidden': True, 'controls': ['button:Sign out='], 'labelsBytes': 29350}
after pointer Sign out: {'status': 'Blood / Wasm / Canvas 2D', 'errorHidden': True, 'controls': ['input:Username=admin', 'input:Password=', 'button:Sign in='], 'labelsBytes': 18062}
WEB SMOKE OK
```

What this verifies:

- `web/surface.wasm` instantiates with **zero imports** (`openWindow` checks `WebAssembly.Module.imports`).
- Blood drove layout/frame output through the host; status reported `Blood / Wasm / Canvas 2D`
  (headless Firefox has no usable WebGPU here, so the host selected its Canvas 2D renderer;
  `ui.wgsl` was not requested in this run).
- Accessibility mirror contains real `<input aria-label="Username">`,
  `<input aria-label="Password">`, `<button aria-label="Sign in">`; typing through the DOM editor
  bridge updated Blood's model (`admin` / `sanguine`), and a real pointer click on the `#surface`
  coordinates activated Sign in.
- Sign in swapped the view to the signed-in catalog with a `Sign out` button; Sign out returned to
  the login view with Username preserved.
- Screenshots: `evidence/web-login.png`, `evidence/web-catalog.png`.
- Earlier exploratory run also confirmed wrong password shows the Blood-rendered error text
  `Invalid username or password` and leaves the form state intact.

### Fallback: build, checks, HTTP smoke

```sh
cd fallback
rm -rf .blood
blood pkg lock          # pkg: 4 verified dependencies (http, schedule, tls, tls.io)
blood build spike_web_fallback.main -o sanguine-admin-fallback
# ok: built spike_web_fallback.main -> sanguine-admin-fallback
# fallback_build_exit=0 fallback_ms=2824  (cold store; includes pkg lock + build)

blood check
# ok: check

blood test
# ok listed=0 picked=5 executed=5 passed=5 failed=0 skipped=0 refused=0
```

HTTP smoke (loopback `127.0.0.1:8791`):

```sh
python3 scripts/fallback_smoke.py
```

Output (`evidence/fallback-smoke.txt`):

```text
GET /admin -> 200 | Set-Cookie: sanguine_admin_sid=...; Path=/admin; Max-Age=43200; SameSite=Strict; HttpOnly
POST login bad CSRF -> 403
POST login wrong password -> 401
POST login ok (https) -> 303 | Set-Cookie: sanguine_admin_sid=...; Path=/admin; Max-Age=43200; SameSite=Strict; Secure; HttpOnly
GET catalog no cookie -> 303
GET catalog with session -> 200
POST logout bad CSRF -> 403
POST logout ok -> 303 | Set-Cookie: sanguine_admin_sid=; Path=/admin; Max-Age=0; SameSite=Strict; HttpOnly
GET catalog after logout -> 303
GET /admin/admin.css -> 200 | text/css; charset=utf-8
GET /admin/admin.js -> 200 | application/javascript; charset=utf-8
GET /healthz -> 200 | text/plain
FALLBACK SMOKE OK
server stdout: fallback listening on http://127.0.0.1:8791/admin
```

Security behavior checked by the smoke output:

- Login form includes hidden `_csrf`; CSRF is compared with `std.crypto.ct_eq`.
- Session cookie is HttpOnly, SameSite=Strict, Path=/admin, Max-Age=43200 (12 h), and adds `Secure`
  when `X-Forwarded-Proto: https`; session ID and CSRF token rotate on successful login; logout
  removes the server session and clears the cookie (`Max-Age=0`).
- All admin responses send `Content-Security-Policy: default-src 'self'; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.
- Catalog shows the 3 placeholder titles (same fixture as the wasm app) for `admin`.

## Artifact sizes and hashes

| Artifact | Bytes |
|---|---:|
| `web/surface.wasm` | 743,110 |
| `web/host.js` | 52,748 |
| `web/render.js` | 42,721 |
| `web/ui.wgsl` | 34,210 |
| `web/window.js` | 13,566 |
| `web/editor.js` | 7,425 |
| `web/abi.js` | 4,138 |
| `web/trap.js` | 1,241 |
| `web/index.html` | 1,501 |
| JS host (6 files) total | 121,839 |
| Web bundle total (wasm+JS+wgsl+html) | 900,660 |
| `fallback/sanguine-admin-fallback` | 905,104 |

SHA-256:

```text
3b5bc7598083e372a5039172f4875add85b1fdae218674e9a58815b10579fd6f  web/surface.wasm
9e126c1555ec398976960546338815a2d4f5b5b8b23dc5f40925c32834f3e3da  fallback/sanguine-admin-fallback
d40ded63c329fcd4892c87d4a9b043a313f4c6616b68a8f9a5ea73017533777f  web/index.html
```

Lock files: root `package.lock` pins 8 deps (`abi`, `ui`, `ui.authority`, `ui.doc`, `ui.handoff`,
`ui.render_plan`, `ui.tokens`, `ui.web`); `fallback/package.lock` pins 4 (`http`, `schedule`, `tls`,
`tls.io`), all commit `2d107f137191b2c89b36998034017627a48fbf34` (tag v0.0.19).

## What the browser host needed / traps observed

- Build flags: `blood build <entry> --target wasm32-unknown-unknown --emit cdylib -o surface.wasm`.
  The manifest lists exported hooks in `ffi: Ffi { symbols: [...] }` as in upstream
  `tools/ui-preview/package.blood`; JS calls `open_surface`, `step_surface`, `edit_surface`,
  `read_surface_*`, `blood_alloc`, `blood_free`.
- Host markup must include `#surface`, `#access`, `#back`, `#labels`; the host creates overlay
  canvases/live regions and injects its base CSS itself.
- Accessibility mirror buttons/inputs have `pointer-events: none`; real users click the `#surface`
  (host hit-tests pointers), so WebDriver `ElementClick` on the mirror button is intercepted by
  `#surface` by design. The smoke test uses real pointer actions on the surface coordinates; the
  mirror button's `onclick` works for assistive activation (`element.click()` triggered the action in
  the exploratory error-state run).
- CSP in `web/index.html` is a `<meta>` tag for this static spike:
  `default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; ...`.
  In production the server must send CSP as a header and keep `'wasm-unsafe-eval'`; the host injects
  one `<style>` element at startup (`ensureHostStyle`), so either allow `style-src 'unsafe-inline'`
  or pre-serve that CSS.

## Limitations / gaps

- **WebGPU not exercised**: headless Firefox here used Canvas 2D. `ui.wgsl` is bundled but the
  WebGPU renderer path needs a desktop/headed browser with WebGPU and a browser matrix test
  (Chromium, Firefox, Safari) before production.
- **Accessibility**: interactive elements are projected as real HTML inputs/buttons with
  aria-labels, but static text lives in canvas pixels in this spike; `#access.innerText` was empty
  and no ARIA text/focus-order audit was done. Keyboard Tab/Enter/Space activation and IME were not
  automated in this smoke (focus ring appeared in the exploratory wrong-password screenshot).
- **No API/auth wiring yet**: the wasm app uses a hardcoded demo login (`admin` / `sanguine`) in
  Blood; no cookie/CSRF/API client yet. The fallback does implement cookie+CSRF/session, but:
  passwords are a plaintext demo constant (no Argon2/KDF), sessions are an in-memory
  `std.hot`-boxed `Map` with no TTL eviction/pruning and are lost on restart, CSRF is accepted only
  as a form field (not `X-CSRF-Token` header), and `Secure` relies on `X-Forwarded-Proto` from a
  trusted proxy.
- **Not embedded/served by the server yet**: `web/` is a static directory smoke-tested with
  `python3 -m http.server`; bundling it same-origin and content-hashing at `/admin` is M2 work.
- **Native `pkg/ui` builds/tests blocked on this toolchain**: the fetched `pkg/ui` Linux C host uses
  GNU inline asm rejected by v0.0.19's external-package `-fno-gnu-inline-asm`; root tests use
  `--engine vm`. The wasm target is unaffected.
- **Fallback package split**: because of that native-link behavior, `fallback` is its own nested
  package rather than a second entry in `spike_web`; it still builds and runs with the same compiler
  and `pkg/http` from v0.0.19.