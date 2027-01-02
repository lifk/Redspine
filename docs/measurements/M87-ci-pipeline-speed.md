# M87 — GitHub pipeline speed-up

**Date:** 2027-01-02  
**Scope:** Reduce local gate time and GitHub Actions wall time/cost without removing verification coverage.

## Measured results

| Pipeline / job | Before | After |
|---|---:|---:|
| Local full offline + Android gate | 115 s | **69 s** (-40%) |
| CI run (push, warm caches) | 7 m 18 s | **4 m 41 s** (281 s, -36%) |
| Core job (checks/tests/build/live/web) | 7 m 18 s | **4 m 41 s** |
| Android job | 3 m 17 s | **2 m 50 s** |
| Docker Compose job | 5 m 07 s | **3 m 01 s** |
| Public-network smoke (parallel/non-blocking) | 4 m 51 s | **3 m 01 s** |
| Preview bundle workflow | 2 m 11 s | **1 m 30 s** (warm; 2 m 01 s latest run) |
| Release artifacts workflow | 4 m 01 s | **2 m 29 s** (warm run) |

## Changes

- **Blood build caches:** fixed the setup action's package cache path to the real `~/.cache/blood/pkgs` and added a per-job reusable build cache for `~/.cache/blood/objs` + `~/.cache/blood/toolchain`, restored from the latest same job/toolchain/lock key and saved after each successful job.
- **Parallel package smoke:** moved the Blood Bank package-install smoke out of `core` into its own push-only job, removing ~25 s from the critical path.
- **Docker build cache:** switched CI Docker build to Buildx with GitHub Actions layer cache (`type=gha`), moved the pinned Blood toolchain install into its own Docker layer before `COPY . .`, and starts Compose with `--no-build`.
- **Release bundle reuse:** `make-preview-bundle.sh` accepts `REDSPINE_SERVER_BIN`; `make-release.sh` now passes the already-built server binary so the preview bundle no longer compiles the server a second time.
- **Parallel live gate:** `scripts/verify-m2.sh` runs the independent live suites (egress TLS, server contract/sync/ingest/acquire, backup, Calibre, metadata, real Web smoke) concurrently with per-step logs, timeouts and status reporting while preserving `PASS/FAIL` counts and output files.

## Verification

- Latest CI push `644a0f8` completed green with all jobs succeeding (core 4 m 41 s, Docker 3 m 01 s, Android 2 m 50 s, package smoke 1 m 47 s, public smoke 3 m 01 s).
- Warm release workflow `18088e5` completed in 2 m 29 s.
- Local full offline + Android gate: **PASS=26 FAIL=0** in **69 s**.
- `python3 scripts/check_scripts.py`: OK; `bash -n scripts/verify-m2.sh`: OK.
