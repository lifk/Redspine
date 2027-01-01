# M66 — Faster, more reliable test gate and hardened CI (Blood testing/CI survey)

**Date:** 2027-01-01  
**Compiler:** Blood v0.0.29 (`blood 0.0.29 (#60aab0c7, store vintage #0a10e4f8)`)  
**Scope:** Survey upstream `anomalyco/blood` and community Blood repositories for testing/CI patterns ([research 27](../research/27-blood-testing-ci-patterns-2027-01-01.md)), then make Redspine's local gate and GitHub Actions faster, deterministic, and regression-resistant without weakening coverage.

## 1. Test gate speed and coverage

- **Native client model tests:** `scripts/verify-m2.sh` now runs `blood test packages/client/src/model_tests.blood packages/client/src/model_jobs_tests.blood --engine native` (override with `M2_CLIENT_ENGINE=vm`). This cuts the client suite from **~40 s to ~1 s** locally and includes the 12 `model_jobs_tests.blood` tests that the previous VM file-only invocation silently omitted. Client count is now **173/173**.
- **Test inventory regression guard:** new `scripts/check_test_inventory.py` discovers all Blood test files under `packages/` (22 files) and fails `verify-m2.sh` if one is not targeted (directly or via package/Android runner). This immediately caught the omitted `model_jobs_tests.blood` case.
- **Static script syntax gate:** new `scripts/check_scripts.py` runs `ast.parse` on active Python files and `bash -n` on shell scripts (including Android emulator scripts not executed in CI), reporting **39 Python / 18 shell** files in the current tree.
- **Fast local mode:** `bash scripts/verify-m2.sh --fast` runs static checks, `blood check --all-errors --frozen`, architecture/lint, all Blood unit suites, Android core tests and agent docs in **~21 s** (`PASS=12 FAIL=0`); full gate remains the release/CI requirement.
- **Full offline gate:** **PASS=26 FAIL=0** in **~99 s** (was ~130 s with 24 checks) after adding the two static steps and client suite speedup; server **92/92**, sync-store **15/15**, egress **9/9** total, metadata **8/8**, Android core **57/57**, live contract **78**, sync **86**, ingest **120**, acquire **33**, backup **33**, Calibre **3**, TLS **21**, Web real smoke OK.

## 2. Reliability improvements in `scripts/verify-m2.sh`

- Per-step `timeout --signal=TERM --kill-after=10s` (default `M2_STEP_TIMEOUT=300s`, `0` disables) and wall-clock durations in step logs/final summary.
- Dynamic free loopback ports allocated in one batch via `scripts/free_ports.py` for the seven local-server suites (prevents fixed-port collisions across parallel sessions and avoids reused-port races).
- `BLOOD_TOOLCHAIN_AUTO=0` and `BLOOD_TEST_TIMEOUT_MS=120000` defaults; `blood check --all-errors --frozen` catches all type/ownership issues without surprising lock/store updates.
- `blood lint --format=compact` diagnostics are kept in step logs instead of discarded to `/dev/null`.
- Full step order puts fast static/unit failures before expensive builds/live/browser tests; Android core tests run in fast mode too, APK build only in full mode.

## 3. GitHub Actions improvements

- New shared composite action `.github/actions/setup-blood/action.yml` used by all workflows:
  - caches pinned toolchain under `~/.blood` keyed by `.blood-version` (official installer already verifies SHA-256 archive checksums fail-closed), installs only on cache miss;
  - caches only the locked package cache `~/.cache/blood/v1/pkgs` keyed by `package.lock`/`**/package.lock` (instead of the whole multi-GB `~/.cache/blood`, which includes generated workspace/object caches);
  - uses `blood pkg fetch --offline` on exact cache hits and `BLOOD_TOOLCHAIN_AUTO=0`; exposes `$HOME/.blood/bin` via `GITHUB_PATH`.
- **CI hardening:** job `timeout-minutes`, `persist-credentials: false` on checkouts, top-level `permissions: contents: read` with write scoped to release publish only, `concurrency` for preview (cancel) and release (serialize), artifact `retention-days` and `if-no-files-found: error` for expected outputs, and dynamic test ports in public/preview/release smoke.
- **Release gating:** on `main`, `release.yml` now runs from `CI` `workflow_run` only when the CI push run succeeds for the tested `head_sha`; tag pushes (`v*`) and `workflow_dispatch` still run directly. Release checkout/build/publish use `RELEASE_SHA` (not the default-branch head) so artifacts match the tested commit; publish permissions remain job-scoped.
- Workflows validated as YAML locally and `scripts/check_scripts.py` passes; GitHub-hosted runners remain the final execution environment for workflow syntax/`workflow_run` behavior.

## 4. Deferred / next candidates

- Keep a periodic VM or `--release` test lane for trap/optimization coverage without slowing every PR (native is the fast default).
- Extend `pkg/verify`/tape property tests to source-descriptor parsing, CBZ manifests, upload chunk state and search tokenization; add golden fixtures where byte output is contract-sensitive.
- Optional nightly Android emulator job modeled on bone-native (KVM, API 35 image, bounded boot, artifact upload) and optional sanitizer/text smoke.
- Consider `actionlint`/`shellcheck`/`zizmor` repo-hygiene lane once pinned binaries are available; no blanket test retries (retry only infra-only failures if ever added).