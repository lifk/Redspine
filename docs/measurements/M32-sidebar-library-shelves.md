# M32 — Sidebar libraries with nested shelves

**Date:** 2026-12-25  
**Scope:** make the WebView sidebar browse-by-library richer by showing each library's relevant shelves nested beneath it, drawing on sidebar patterns from leading self-hosted library managers.  
**Status:** verified: Web VM tests **49/49**, server tests **22/22**, real-browser smoke `WEB REAL SMOKE OK`, full gate **23/23**.

## Peer inspiration

- Peer library managers keep **Libraries** and **Shelves/Collections** as clearly separated sidebar groups with counts, compact typography and quick access to an **All books** view.
- They also make hierarchy visible: expandable parent rows, indented child rows, and small count badges so browsing feels like navigating a collection rather than opening a settings panel.
- Redspine already had separate Libraries and Shelves lists, but a library could not reveal the shelves relevant to it. This pass adds a lightweight expandable library tree while keeping shelves global when no library is selected.

## Implementation

- **All books** row at the top of the sidebar Libraries section; clears library/shelf filters and opens the unfiltered catalog context.
- **Expandable libraries:** libraries with at least one overlapping shelf show a `▸` indicator when collapsed and `▾` when active. Selecting a library expands it and shows its shelves nested underneath; selecting the active library again collapses it back to All books.
- **Nested shelves with per-library counts:** shelf counts under a library are the intersection of that library's `work_ids` and the shelf's `work_ids`, computed client-side from the existing facets payload (`collection_overlap_count`) — no API or schema change. Selecting a nested shelf applies both `library` and `collection` filters; the server already supports combining them.
- **Active shelf toggle:** selecting the active nested shelf clears the shelf filter while keeping the library open; selecting another nested shelf switches shelves within the same library.
- **Global shelves:** when no library filter is active (Home or Library browsing all books), a separate **SHELVES** section lists shelves with total counts. When a library is expanded, shelves are shown in that library's branch instead of duplicating the global list.
- **Overflow hints:** up to 6 libraries, 5 nested shelves per library and 6 global shelves are shown; extra entries render `+ N more …` hints and remain available in Filters & shelves.
- Mobile continues to use the Filters & shelves panel; the desktop sidebar uses indented dot rows and warm active highlights consistent with the rest of the WebView.

## Verification

- `blood check` root and `packages/web`: OK.
- Web VM tests: **49/49** (new overlap/combined-filter/toggle coverage).
- Server tests: **22/22** (no server changes required).
- Real-browser smoke: `WEB REAL SMOKE OK` via `/view`.
- Headless desktop visual check with temporary demo shelves confirmed: Home shows collapsed libraries + global shelves; active Ebooks expands nested Favorites/Summer Reading/Want to Read with per-library counts; nested Favorites shows the 3 Ebooks matching Ebooks ∩ Favorites; active Paper shows only overlapping shelves; temporary shelves were removed afterwards.
- Full gate `bash scripts/verify-m2.sh`: **PASS=23 FAIL=0**.
