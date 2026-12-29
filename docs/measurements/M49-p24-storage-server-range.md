# M49 — P2.4 storage server status and delete-by-range

**Date:** 2026-12-29  
**Scope:** close the P2.4 Downloads & storage gaps.

## Changes

- **Model:** `storage_server_line` renders server URL, version/connected state and server DB/blob MiB from `/api/v1/backup/status` (opening the Storage section now loads that status); `storage_location_line` adds platform storage-folder info. Added numbered range parsing/validation and `offline_delete_range` plus `arm_storage_delete_all`/`arm_storage_delete_range`/`confirm_storage_delete`/`cancel_storage_delete` two-step danger flow; removing an active download clears the active/busy state; clearing the image cache leaves downloads untouched.
- **UI:** Downloads & storage panel (and the Android General app panel) shows server status, storage folder, numbered downloaded rows with KiB size, Delete all and Delete range controls with inline validation and Cancel/Delete permanently confirmation; low-space warning and free-space guard remain.
- **Tests/QA:** client model tests 142/142 (server line, backup fetch, range validation/deletion, confirmation, cache-clear isolation); server tests 71/71 and full gate rerun; Phase 4 emulator QA 40/40 with seeded offline downloads, storage panel screenshot, range delete confirmation, post-delete count and notice; refreshed evidence under `packages/android/evidence/phase4`.

## Remaining

- Other Phase 1–4 partials (P1.6/P1.8/P2.1/P3.8/P4.2/P4.3/P4.5/P4.6) remain tracked in design 17.
