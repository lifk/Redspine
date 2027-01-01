# M80 — Press-and-hold chapter marks all up to it read

**Date:** 2027-01-02  
**Scope:** Add a direct long-press chapter gesture in Work Detail to mark every chapter up to and including the pressed chapter as read.

## What changed

- **Long-press gesture:** Pressing and holding a chapter row for 450 ms marks all chapters in reading order from the start through the pressed chapter as read (inclusive). Already-finished chapters are skipped instead of sending redundant updates; the batch reuses the existing sequential chapter progress API and refreshes the chapter list afterward.
- **Feedback and haptics:** Successful long presses set the standard haptic pulse, show a `Marked N chapters as read` notice, and update `work_next_chapter_id` through the existing chapter status path. If nothing needed changing, a `Chapters already read` notice appears.
- **Tap behavior preserved:** Normal taps still open openable chapters (and toggle selection in chapter select mode). Pointer movement past 12 px cancels the long press, and a fired or dragged press suppresses the trailing click for 250 ms so the reader does not open unexpectedly.
- **Accessibility preserved:** Openable chapter rows keep their `on_click` activation/accessibility control alongside the raw input gesture handler.
- **Discoverability:** A caption below the chapters heading reads `Press and hold a chapter to mark all up to it read` while not in select mode.

## Verification

- `blood check`: OK; `blood lint`: exit 0; `python3 scripts/check_architecture.py`: OK.
- Client model tests: **182/182** (new long-press test covers movement cancellation, inclusive marking, already-read skipping, notice text, trailing-click suppression, select-mode tap, normal-open tap, and accessibility click path); server **100/100**.
- Full offline + Android gate: **PASS=26 FAIL=0** in **109 s**.
- Live Web/Marionette check on a four-chapter work: pressing and holding `Ch. 372` marked `Ch. 370`, `Ch. 371` and `Ch. 372` finished while leaving `Ch. 374` unread, showed `Marked 3 chapters as read`, did not open the reader on release, and normal tap in chapter select mode still selected the chapter.
- Artifacts: `surface.wasm` **4,947,748 bytes**, APK **0.2.237 / versionCode 1237** SHA-256 `2610856d33c91192db8c6cf10506d995bdb85cccd519dc20b1db10cb789606b4`.
