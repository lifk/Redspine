# M33 — Stable Android debug signing and update install fix

**Date:** 2026-12-25  
**Scope:** diagnose and fix "App was not installed" when installing the Redspine Android APK over an existing install.  
**Status:** verified: reproducible signature mismatch fixed with a stable debug keystore and monotonic `versionCode`; Android build/tests OK; full gate **23/23**; updated edge APK installs over the previous stable-key build with `adb install -r`.

## Root cause

- `packages/android/build-apk.sh` generated a fresh debug keystore under `$ANDROID_SDK/redspine-reader-debug.keystore` whenever that file did not exist.
- GitHub Actions Android runners start from a fresh SDK each job, so every push rebuilt the edge APK with a **different signing certificate**. Local builds used a different key again.
- Android rejects an update whose signing certificate differs from the installed package: `INSTALL_FAILED_UPDATE_INCOMPATIBLE` (shown by OEM installers as "App not installed").
- Reproduced on the emulator:
  - Existing installed build cert: `b41a5e55…` (local key).
  - Published edge APK cert: `d53b6d23…` (previous CI key).
  - `adb install -r edge-redspine.apk` -> `INSTALL_FAILED_UPDATE_INCOMPATIBLE: Existing package dev.luis.redspine.app signatures do not match newer version`.
  - Fresh install of the same edge APK succeeded, confirming the APK itself was valid.
- A secondary issue: `versionCode` was hardcoded to `2`, so even with a matching key future uploads would not present a newer build number.

## Fix

- Added a stable, public, **non-secret debug keystore** at `packages/android/android/redspine-debug.keystore` (`.gitignore` exception added). Its certificate SHA-256 is `b41a5e5511644d6a09ea5a5d8772f704def9d3ecf0c40ffbbb4a9d4d2c6cc785`.
- `build-apk.sh` now:
  - uses that keystore by default (`REDSPINE_KEYSTORE`, `REDSPINE_KEYSTORE_PASS`, `REDSPINE_KEY_ALIAS`, `REDSPINE_KEY_PASS` overrides supported) and fails clearly if missing instead of silently generating a new key;
  - computes `versionCode = 1000 + git rev-list --count HEAD` (`REDSPINE_VERSION_CODE` override), keeping `versionName` `0.2.0` for compatibility.
- Release and CI Android checkouts use `fetch-depth: 0` so commit-count `versionCode` is stable and monotonic.
- Release notes explain the stable debug signing key and the one-time uninstall needed only for installs signed by an older test key.

## Verification

- Local `build-apk.sh`: built APK `versionCode=1068`, signer SHA-256 `b41a5e55…`; `adb install -r` over the emulator's existing local-key build succeeded and preserved the package (update path).
- Fresh install of the previously published edge APK succeeded after uninstall (confirms APK integrity).
- Installing the new stable-key APK fresh and then `adb install -r` over itself both succeeded; versionCode `1068`.
- `bash scripts/verify-m2.sh`: **PASS=23 FAIL=0** (Android tests + APK build included).
- After push, the edge Release workflow rebuilds `redspine-android-arm64-debug.apk` with the stable key and `versionCode=1069`; installing that edge APK over the local stable-key build with `adb install -r` succeeds.

## One-time action for existing installs

If an older Redspine test build is installed (signed by a previous ephemeral key), uninstall it once, then install the latest edge APK. Reading progress is stored on the server; pairing the reader again restores the library and synced progress. From this build onward, updates keep the same key and install without uninstalling.
