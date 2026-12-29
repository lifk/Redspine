# M44 — Android update check off the main thread

**Date:** 2026-12-29  
**Scope:** Android app update check and synchronous HTTPS bridge.

## Problem

Tapping **Check for updates** in Options showed:

`Update check failed: HTTPS request failed: android.os.NetworkOnMainThreadException`

The shared client called the synchronous JNI `HttpURLConnection` bridge from the UI event handler, so Android rejected every update-check request before it reached the network. The same synchronous bridge could also be reached by TLS requests in the legacy native flow.

## Fix

- Shared Options update check now uses the existing cancellable `AndroidHttps.start` worker queue: the tap transitions to `update_checking=1`, frames keep ticking while the request is pending, and completion applies `UpdateChecked` / `UpdateCheckFailed` on the UI thread, syncs the client model and writes the shared status.
- Pending update-check requests are cancelled when the client session resets.
- The synchronous `redspine_android_https_request` bridge now runs `rp_https_request_do` on its own short-lived pthread and joins it, so any remaining synchronous HTTPS caller cannot trigger `NetworkOnMainThreadException`.

## Verification (2026-12-29)

| Check | Result |
|---|---|
| Root `blood check` | **ok** |
| Client model tests | **121/121** |
| Android core tests | **56/56** |
| Android arm64 cdylib + debug APK | **ok** |
| Emulator `redspine35x` Options update check (0.2.140 / build 1140) | status transitioned `update_checking=1` → `update_checked=1`, UI showed **You are up to date (v0.2.140 · build 1140)**, no `NetworkOnMainThreadException` in logcat |
| Emulator update-available path (0.2.100 / build 1000 against 0.2.140 manifest) | `update_checked=1`, `update_available=1`, UI showed **Update available: 0.2.140 (build 1140)** with **Download & install** |

## Notes

- The older installed build still has the client-side bug; installing the fixed build once manually restores in-app update checks for future releases.
- Pre-existing dirty `packages/android/artifacts/*` files were preserved and not included.
