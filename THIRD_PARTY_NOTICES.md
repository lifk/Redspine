# Third-party notices and tooling

Redspine is a personal test project; no project license has been chosen yet. The repository
does not vendor third-party source trees, but it links, uses, or targets the following external
software and services:

| Component | Use | License / terms | Location in repo |
|---|---|---|---|
| **Blood** compiler/runtime/stdlib/packages (`github.com/anomalyco/blood`, pinned v0.0.29; release archive includes its own `LICENSE` and `THIRD-PARTY-NOTICES.md`) | Compiler, stdlib, `pkg/http`, `pkg/ui`, `pkg/zip`, `pkg/xml`, `pkg/pdf`, `sql`/`bsqlite` | See upstream Blood `LICENSE` / `THIRD-PARTY-NOTICES.md` | Toolchain install (`tools/install/install.sh`, `.blood-version`); package locks pin Blood packages |
| **`adonm/blood-web` `pkg/html`** (`github.com/adonm/blood-web`, v0.11.0, package version 0.9.0) | Tolerant WHATWG HTML5 parser / flat-arena DOM for EPUB XHTML content, vendored as the `blood_html` workspace package under `packages/android/vendor/blood_html` (originally `adonm/blood-html` v0.3.0) | Apache-2.0 (license text in `packages/android/vendor/blood_html/LICENSE`) | Vendored source with local namespace rename `html` → `blood_html`; no runtime network dependency |
| **`gamenerds/blood-webp`** (`webp`, v0.1.1) | Pure-Blood WebP cover variant encoder | BSD-3-Clause (port of libwebp 1.6.0; package lock pins tag/commit) | `packages/server/package.blood` dep; not vendored |
| **`Xxcreepz/blood-exif`** (`exif`, v0.1.0) | Pure-Blood JPEG EXIF orientation + upright pixel rotation for covers | MIT (package lock pins tag/commit) | `packages/server/package.blood` dep; not vendored |
| **`Blood-Libs/whatwg-url`** (`whatwg_url`, v0.2.0) | Pure-Blood WHATWG URL parsing/joining for egress policy and redirect resolution | MIT (package lock pins tag/commit) | `packages/egress/package.blood` dep; not vendored |
| **OpenSSL** (system `libssl`/`libcrypto`) | Audited native TLS for `packages/egress` on Linux x86-64 | Apache-2.0 (OpenSSL 3+/4.x) | Linked dynamically by `packages/egress`; not vendored |
| **libsodium** (system `libsodium`) | Argon2id password hashing in `packages/server` | ISC | Linked dynamically by `packages/server`; not vendored |
| **PDFium** (`chromium/8218` prebuilt by `bblanchon/pdfium-binaries`) | PDF page rasterization for the Android PDF reader and M1 S3 spike | MIT packaging license (Benoit Blanchon) plus bundled third-party licenses in the upstream archive; see `spikes/s3-pdf/include/PDFIUM_LICENSE.txt` and the upstream `licenses/` directory | `libpdfium.so` is **not committed**: Android fetches and SHA-256-verifies it via `packages/android/tools/fetch-pdfium.sh`; M1 S3 uses `SPIKE_PDFIUM_LIB` |
| **Android SDK / NDK / build-tools** | Building/signing the Android APK and host C sources | Android SDK License / NDK License (tooling only) | CI installs via `sdkmanager`; not vendored |
| **Firefox** (headless + Marionette) | Browser smoke tests for the WebView | MPL-2.0 | Test/dev tooling only; not vendored |
| **Open Library** (`openlibrary.org`) | Metadata lookup (title/author/ISBN search) | Open Library data/API terms; see openlibrary.org | Network adapter in `packages/metadata`; users must respect its rate limits/terms |
| **Python 3 standard library** | Live test scripts, benchmarks, Mock TLS/HTTP servers | PSF License | Scripts under `packages/*/scripts`, `packages/server`, `scripts/` |

## Test data and credentials

- `packages/egress/fixtures/tls/` keys/certificates are throwaway test fixtures generated locally
  by `scripts/gen_fixtures.sh`; they are gitignored and never committed. They must never be used
  outside tests.
- Test scripts use obvious dummy passwords/codes (for example `redspine-pass-123`). They are not
  production credentials and are scoped to local/CI test databases.
- No real API keys, tokens, keystores, or private keys are committed. Provider keys (for example
  a Google Books API key) are configuration/secrets and must be supplied by the operator in a
  deployment secret store.

## Assets

`assets/redspine-logo.png`, `assets/redspine-logo-256.png`, and `assets/redspine-logo.svg` are the
project's own Redspine logo assets (original work created for this project).