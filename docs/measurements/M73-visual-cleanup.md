# M73 — Book detail links, description spacing, centered chips and card overflow

**Date:** 2027-01-01  
**Scope:** Resolve the reported visual/layout cleanup issues across Work Detail, Settings toggles, Library cards and shared reader buttons.

## Changes

- **Clickable book metadata:** Work Detail authors and series are now compact accent link buttons wired to the existing `Msg.OpenAuthorInLibrary` / `Msg.OpenSeriesInLibrary` filtered Library views across every hero layout (phone/fold/desktop/external compact) and the fold side pane. The overview metadata splits into first-published text, a clickable series row and a genre summary, while genre/source-tag chips remain clickable.
- **Description width:** added `ui_para_fill` (body-scale 0.92 with a 0.44 em average glyph budget) and removed the extra 24–32 px inset from the book description paragraph so text fills the card width instead of wrapping into a narrow column.
- **Centered button labels:** Work Detail genre/source-tag chips and reader chapter/HUD nav buttons now set centered text with `TextTrim.Cap`; the remaining local button styles were audited.
- **Settings toggle bleed:** `ui_switch` now hides its accessibility label text (transparent 1 pt ink) so the hidden button label no longer paints clipped text behind/above the toggle track in Privacy & security and Reader settings.
- **Library card titles:** card title wrapping now computes available width after reserving the quick-actions button, clamps to two lines with ellipsis via a shared helper, and uses single-line `TextTrim.Cap`; author truncation scales to the card width. This stops long titles from overflowing into authors/meta rows. The SourceBrowse card title clamp helper also gets proper ellipsis on short wrapped last lines.

## Verification

- `blood check --all-errors`: OK.
- `python3 scripts/check_architecture.py`: OK (pure=5 batches=9 size_budget=4000).
- `blood lint --format=compact`: exit 0 (existing baseline advice only).
- Seeded real-server browser checks: phone 390 px Library grid long title no longer overlaps author; Work Detail hero/metadata shows clickable Javier Negrete and Saga de Tramórea #4 controls (author click lands on author-filtered Library with `Filters (1)`), description fills the card width, genre chips centered; Privacy & security toggles render cleanly without clipped label text; desktop 1280 px Work Detail layout checked.
- Full offline + Android gate: **PASS=26 FAIL=0** in **113 s** (server **100/100**, client **177/177**, live contract **78**, sync **86**, ingest **120**, acquire **33**, TLS **21**, backup **33**, Calibre **3**, Web real smoke OK, Android build OK, agent docs OK).
- Artifacts: web `surface.wasm` rebuilt (**4,860,130 bytes**), Android APK rebuilt **0.2.230 / versionCode 1230** SHA-256 `41adb7ced635bbd864a13b293026bd72e0a5edbaa7e45487b875ce1b27761e44`.
