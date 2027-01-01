# M82 — Paginate source search results in infinite scroll

**Date:** 2027-01-02  
**Scope:** Fix source-browser infinite scrolling appearing broken after a search, including after reading a chapter and returning to the search list.

## Root cause

- Source search was hardcoded to page 1: `search_source` always sent page 1, `on_source_search` reset `source_browse_page = 1` and `source_browse_has_more = false`, and `maybe_load_more_source_feed` returned `false` whenever the active tab was `search`.
- Because search results could not paginate, scrolling the result list after returning from a chapter/reader did nothing. The server and request body already supported a `page` field, but the client never used it.

## What changed

- **Search pagination state:** extracted `load_source_search_page(page)`; page-1 `search_source()` still clears previous results/chapters/selection, while page > 1 keeps current results and sends the next search page with the existing query and filters. `source_browse_page`, `source_browse_request_page`, `source_browse_has_more` and failure/retry handling now work for search just like Popular/Latest.
- **Infinite-scroll routing:** `maybe_load_more_source_feed` and `load_more_source_feed` now load subsequent search pages when the Search tab is active; `retry_source_feed` retries the failed search page while retaining already-loaded results.
- **Append + duplicate guard:** `on_source_search` appends page > 1 results, skips entries whose `remote_id` is already loaded, and stops `has_more` when a page yields no new items (so plugins without page support cannot loop duplicates forever). Page 1 replaces results and sets `has_more = item_count > 0`.
- **UI copy:** the search tab now shows the same `Keep scrolling for more`/loading/error sentinel and `End of search results` at the end instead of hiding the sentinel for search.

## Verification

- `blood check`: OK; `blood lint`: exit 0; `python3 scripts/check_architecture.py`: OK.
- Client model tests: **184/184** (updated search-tab assertions plus new test covering search page 2/3 append, duplicate-page stop, and search → open result → read chapter → back → infinite scroll page 2); server **100/100**.
- Full offline + Android gate: **PASS=26 FAIL=0** in **112 s**.
- Live Web/Marionette check with a static paginated JS test source: searched, opened Manga 1, read Ch. 1, returned to the Search results list, scrolled, and observed results loading beyond page 1 (visible max index advanced from 6 to 64 across pages).
- Artifacts: `surface.wasm` **4,969,579 bytes**, APK **0.2.239 / versionCode 1239** SHA-256 `287ed763a0109548089fe898c0a36173a32e1f4b36a8f075ae10424d025c12eb`.
