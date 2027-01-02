# M88 — Work series metadata editing

**Date:** 2027-01-02  
**Scope:** Restore the missing Series and Series position fields in the Work Detail metadata editor so missing or incorrect books can be attached to a series without recreating them.

## Changes

- **Server PATCH contract:** `PATCH /api/v1/works/{id}` now accepts optional `series_name` and `series_position` fields alongside the existing metadata fields. Empty `series_name` clears the work's series link and position; position-only updates keep the current series; a non-empty position without any series returns `422`.
- **Series directory reuse:** updating a work's series looks up an existing active `series` row case-insensitively before creating one, updates the primary `work_series` link (with `position_label`), keeps `work_search.series` in sync for FTS search, and runs in the same revision-checked transaction as the other work metadata. `create_work` also reuses existing series rows by name instead of inserting duplicates.
- **Client model and UI:** added `work_edit_series` / `work_edit_series_position` state populated from Work Detail responses and included in the rich metadata PATCH body; added Series and Series position fields to both compact and desktop Edit book details panels and updated the help copy. Clearing the Series field removes the link on save.
- **Tests:** server integration test covers attaching a series, clearing it, rejecting position-only creation without a series, series reuse on new work creation, and position-only updates; client model tests cover series fields in the patch body, Work Detail parsing, and save-response refill.

## Verification

- `blood check`: OK.
- `python3 scripts/check_architecture.py`: OK (`pure=5 batches=9 size_budget=1000 fn_budget=850`).
- Client model suites: **184/184**; server suites: **100/100**.
- Full offline + Android gate: **PASS=26 FAIL=0** in **96 s** (server 100/100, client 184/184, live contract 78, sync 86, ingest 120, acquire 33, TLS 21, backup 33, Calibre 3, Web real smoke OK, Android core tests/build OK, agent docs OK).
- Artifacts rebuilt: web `surface.wasm` **5,020,915 bytes**, SHA-256 `74a6c866d1228eff46ce831b41933f0ada069b53a068d360784a0806ddcc1c25`; Android APK **0.2.260 / versionCode 1260**, SHA-256 `eed2f35bef40e2ade471420d84b08afa98f387e2c7be268242fae54d37c5135e`.
