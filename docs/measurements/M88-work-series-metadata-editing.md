# M88 — Work series metadata editing

**Date:** 2027-01-02  
**Scope:** Restore the missing Series and Series position fields in the Work Detail metadata editor so missing or incorrect books can be attached to a series without recreating them.

## Changes

- **Server PATCH contract:** `PATCH /api/v1/works/{id}` now accepts optional `series_name` and `series_position` fields alongside the existing metadata fields. Empty `series_name` clears the work's series link and position; position-only updates keep the current series; a non-empty position without any series returns `422`.
- **Series directory reuse:** updating a work's series looks up an existing active `series` row case-insensitively before creating one, updates the primary `work_series` link (with `position_label`), keeps `work_search.series` in sync for FTS search, and runs in the same revision-checked transaction as the other work metadata. `create_work` also reuses existing series rows by name instead of inserting duplicates.
- **Client model and UI:** added `work_edit_series` / `work_edit_series_position` state populated from Work Detail responses and included in the rich metadata PATCH body; added Series and Series position fields to both compact and desktop Edit book details panels and updated the help copy. Clearing the Series field removes the link on save.
- **Series autocomplete:** the Series field now filters the loaded catalog series facets as you type (case-insensitive prefix matches first, then substring matches, up to eight chips; an empty field lists the most-used existing series). Tapping a chip fills the field. If the typed name matches no existing series, the form shows “New series — saving will create it.” and saving still creates the new series. Successful saves also update the local facet count/list so newly created or reassigned series appear in autocomplete immediately without waiting for a catalog refresh.
- **Tests:** server integration test covers attaching a series, clearing it, rejecting position-only creation without a series, series reuse on new work creation, and position-only updates; client model tests cover series fields in the patch body, Work Detail parsing, and save-response refill.

## Verification

- `blood check`: OK.
- `python3 scripts/check_architecture.py`: OK (`pure=5 batches=9 size_budget=1000 fn_budget=850`).
- Client model suites: **184/184**; server suites: **100/100**.
- Full offline + Android gate: **PASS=26 FAIL=0** in **99 s** (server 100/100, client 184/184, live contract 78, sync 86, ingest 120, acquire 33, TLS 21, backup 33, Calibre 3, Web real smoke OK, Android core tests/build OK, agent docs OK).
- Artifacts rebuilt: web `surface.wasm` **5,034,630 bytes**, SHA-256 `b36eb31b8cf8b234da0a77484eacac55f9f2659a4bf300c15d676d1b0f3817ea`; Android APK **0.2.261 / versionCode 1261**, SHA-256 `8f25a5fb2cd8bcaf932d2fb145eabb73d0b2552139a822651224ea04c6cd85f5`.
