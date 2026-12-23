# PDFium Android prebuilt

Redspine Reader packages PDFium `chromium/8218` (PDFium 161.0.8218.0) for
`android-arm64` to rasterize PDF pages on-device for the v1 `fixed_pages`
reading coordinate space.

- Source: `https://github.com/bblanchon/pdfium-binaries/releases/download/chromium/8218/pdfium-android-arm64.tgz`
- Archive SHA-256: `a6c7d074a41e049d61b6ca748fa87baed9da92db2e70f66e84cfd371db425aa3`
- `libpdfium.so` SHA-256: `42c0c8a165aa161ced8e867f2c3c61a3280c311fee64afee546f90deb4ad353d`
- License: MIT packaging copyright (Benoit Blanchon) plus bundled third-party
  licenses in the upstream archive's `licenses/` directory; see
  `THIRD_PARTY_NOTICES.md` at the repository root.

`libpdfium.so` is **not committed**. `tools/fetch-pdfium.sh` downloads and
verifies it into `arm64-v8a/` (gitignored), and `build-apk.sh` calls the
script automatically when the library is missing. Override the path with
`REDSPINE_PDFIUM_LIB=/path/to/libpdfium.so`.

The app opens it lazily with `dlopen("libpdfium.so")` from
`packages/android/pdfium_shim.c`; no PDFium headers or link-time dependency are
required by the Blood build.
