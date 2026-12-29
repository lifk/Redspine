# 16 — Acquisition Final Audit (2026-12-29)

**Scope:** `acquire.blood`, `acquire_protocol.blood`, `acquire_extract.blood`, `jobs.blood`, `sandbox.blood`, `sandbox_shim.c`, `settings.blood`, `api.blood` acquisition routes, and the shared client Options/Imports flow.  
**Constraint:** IRC TLS certificate verification stays opt-in/off by default per operator decision; verified OpenSSL TLS is available when `irc_verify_tls=true` or a CA file is configured.

## Audit findings and resolutions

| Area | Finding | Resolution |
|---|---|---|
| Worker isolation | Acquisition ran in the HTTP process in earlier iterations; later worker subprocesses still had full filesystem access. | Background and explicit jobs run in detached worker subprocesses; workers apply Linux Landlock fail-closed before opening the DB (`sandbox_shim.c` / `sandbox.blood`), allowing RW DB/blob dirs (quarantine/caches) and RO system CA/DNS files only. A post-confinement self-check refuses to start if `/proc/version` is readable. |
| Untrusted files | Downloads/extraction needed a bounded scratch area and cleanup. | Each job gets `blobs/quarantine/<job-id>/` mode 0700, used for extraction, cleaned on exit and pruned after TTL if orphaned. |
| Retention | Terminal acquisition requests/results and quarantine leftovers could accumulate indefinitely. | Server ticker runs `acquisition_retention_cleanup`: deletes terminal requests older than `REDSPINE_ACQUISITION_RETENTION_S` (default 7 days), cancels/clears stale `awaiting_selection` results, and removes stale quarantine directories. |
| Search pacing | A `Pacer` helper existed and was unit-tested but was not used by the job path, so separate job processes did not enforce channel search spacing. | Added persistent DB-backed pacing (`acquisition_last_search_ms` in `app_setting`) around search jobs. Minimum spacing is 10 s; `REDSPINE_IRC_SEARCH_SPACING_MS` can raise it up to 600 s. Pure wait-calculation assertions added to `api_tests.blood`. |
| IRC memory bounds | Incoming IRC lines could grow until newline without a bound. | IRC line reader now fails `Protocol` if the pending buffer exceeds 64 KiB. |
| Results DCC size | Search-result DCCs shared the 64 MiB book-download cap. | Search result DCC uses a dedicated 4 MiB `DccPolicy` cap before downloading/parsing. |
| Type spoofing | Direct downloads named `.epub`/`.cbz`/`.pdf` were accepted by extension alone before staging analysis. | `process_download` now verifies ZIP magic for epub/cbz and `%PDF-` magic for pdf before storing the extracted file. |
| Honest client identity | CTCP VERSION/USER still used a stale hardcoded `0.19` string. | Replies and IRC USER now use `SERVICE_VERSION`. |
| DCC policy (verified existing) | Sender nick/allowlist, public IPv4 only, port range 1024–65535, max 64 MiB, connect/idle/total deadlines, filename sanitization, exact-size receive with SHA-256. | Retained with loopback override limited to explicit test mode env; live mock tests cover success and policy rejection tests cover failure paths. |
| Safe extraction (verified existing) | Single-file ZIP only, path traversal/backslash/NUL/control checks, symlink/dir/non-regular entry rejection, entry count/size/uncompressed/ratio bounds. | Retained; direct-file magic validation added above. |
| Staging/import boundary | Acquired files must not bypass review or analysis. | Acquisition inserts a staged import with `auto_approve=0` and enqueues `ingest.analyze`; operator reviews in Imports; approval is the only path creating an asset/work. |
| Cancellation/retry | Queued/retryable states, lease reclaim, retry backoff and terminal `canceled` fencing are covered. A running job’s in-flight network read is not forcibly interrupted mid-syscall; cancellation takes effect at job finish/claim boundaries. | Documented residual behavior; policy/network failures fail closed and are not retried unless marked retryable. |
| TLS / CA paths | Verification is opt-in by user constraint; worker Landlock restricts CA file reads to allowed RO paths. | Verified native TLS used when enabled; custom CA files outside system paths must be under `REDSPINE_WORKER_RO_PATHS` (or `/etc`) for worker jobs. |

## Verification

- `blood check`
- `server api_tests` (includes acquisition protocol, pacing wait, DCC policy assertions)
- `python3 packages/server/live_acquire_test.py` (33 checks: options, search/selection/download, mock TLS IRC/DCC, quarantine cleanup, retention TTL)
- `python3 packages/server/live_ingest_test.py` (91 checks, including worker-isolated analysis jobs)
- Offline gate `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh` **PASS=20 FAIL=0**

## Accepted residual constraints

- IRC TLS certificate verification default stays off per operator instruction; enable `irc_verify_tls` with a CA bundle for verified TLS 1.2+.
- IRC/DCC remains IPv4-only and has no SASL/auth options; live validation uses the local TLS mock server rather than public IRC networks.
- Workers still have network access for acquisition/metadata jobs and run as the same OS user, confined on the filesystem by Landlock (network namespaces are out of scope).
