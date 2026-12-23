# Metadata — OpenLibrary enrichment over TLS egress (M2/M3 start)

**Date:** 2026-12-23 · **Package:** `redspine_metadata` (`packages/metadata`) · **Compiler:** Blood v0.0.19 (`#5e13f0cd`).

## What this provides

A provider-neutral metadata adapter on top of `redspine_egress` (OpenSSL FFI, no skip-verify/plaintext fallback):

- `normalize_isbn(raw) -> Option<str>`: strips hyphens/spaces, validates ISBN-10 (X allowed) and ISBN-13 (978/979) check digits, converts ISBN-10 to ISBN-13; never repairs invalid input.
- `parse_openlibrary(body) -> Result<Vec<ProviderCandidate>, MetadataError>`: strict typed decode of OpenLibrary `search.json` docs into `{source, source_ref, title, subtitle, authors, publish_year, publishers (max 8), isbn13, cover_id, cover_url}`; skips docs without a title; rejects malformed JSON.
- `ol_isbn_path`, `ol_search_path` (RFC 3986 query encoding), `cover_url`.
- `lookup_isbn(isbn, timeout_ms)` and `lookup_search(title, author, limit, timeout_ms)` using `redspine_egress.https_request` against `https://openlibrary.org/search.json` (requires `redspine_egress.TlsNative` + `std.mem.Arena` at the call root).
- CLI `redspine_metadata.main`: `isbn <isbn>` / `search <title> <author> [limit]`.

Server wiring: `GET /api/v1/metadata/lookup?q=&author=&isbn=&limit=` (web cookie or device Bearer auth) returns `{candidates:[...]}`; never creates catalog rows. Invalid ISBN/query → `422 invalid_isbn`/`validation_failed`; provider failures → `502 provider_unavailable`/`provider_error`.

## Verification

```sh
export PATH=<blood-bin>:$PATH
cd packages/metadata
blood check .                 # ok: check
blood test .                  # listed=0 picked=3 executed=3 passed=3 failed=0 refused=0
blood build redspine_metadata.main -o <tmp>/redspine-metadata
<tmp>/redspine-metadata isbn 9780441013593
<tmp>/redspine-metadata search 'The Left Hand of Darkness' 'Le Guin' 2
python3 ../server/live_metadata_test.py --binary <tmp>/redspine-server --port 18084
# METADATA_LIVE_TESTS passed=11 failed=0
```

Recorded fixtures: `fixtures/openlibrary_left_hand.json` (3,965 B), `fixtures/openlibrary_isbn_dune.json` (5,577 B). Live CLI output:

```text
candidates=2
candidate source=openlibrary title=Dune authors=Frank Herbert year=1965 isbn13=9780441013593 cover=https://covers.openlibrary.org/b/id/11481354-M.jpg key=/works/OL893414W
candidate source=openlibrary title=Dune authors=Frank Herbert year=2005 isbn13=9780441013593 cover=https://covers.openlibrary.org/b/id/15265842-M.jpg key=/works/OL46110345W

candidates=2
candidate source=openlibrary title=The Left Hand of Darkness authors=Ursula K. Le Guin year=1969 isbn13=9780441478118 cover=https://covers.openlibrary.org/b/id/10618463-M.jpg key=/works/OL59800W
...
```

## Tests

- Blood: ISBN check-digit/conversion cases; URL builder/encoding + empty query rejection; fixture parsing including Unicode/escaped quotes, missing fields, empty docs, malformed JSON errors.
- Live server (`packages/server/live_metadata_test.py`, 11 checks): unauthenticated 401; cookie-auth title+author lookup returning the real OpenLibrary candidate with cover URL; pairing + Bearer ISBN lookup returning Dune/Frank Herbert; invalid/malformed ISBN → 422 `invalid_isbn`; empty query/bad limit → 422; lookup creates no works; server log contains no secrets. Transcript: `packages/server/evidence/metadata-live.log`.

## Limitations / next

- Only OpenLibrary search adapter; Google Books (needs API key), Hardcover, Internet Archive, ISBNdb not implemented. No provider cache/quota/backoff/single-flight yet; each lookup is one live request (10 s timeout, 4 MiB cap).
- No server persistence of metadata claims, no admin review/accept endpoint, no enrichment job/queue, no cover image download/proxy. `/api/v1/metadata/lookup` is read-only lookup.
- Only `search.json` fields `key,title,author_name,first_publish_year,publisher,isbn,cover_i`; no editions/edition-specific ISBN selection; ISBN lookup stamps the requested canonical ISBN on returned records.
- Live tests require network access; CI should use the recorded fixtures (`parse_openlibrary`)

---

## Google Books provider + combined lookup (2026-12-23)

- **Adapter:** `gb_isbn_path`, `gb_search_path`, `parse_googlebooks`, `gb_year`, `gb_cover_url`, `lookup_googlebooks_isbn`, `lookup_googlebooks_search`; optional `GOOGLE_BOOKS_API_KEY`/`REDSPINE_GOOGLEBOOKS_KEY` appended to requests; covers normalized to `https://books.google.com/books/content?...`; `lookup_isbn_all`/`lookup_search_all` combine OpenLibrary then Google Books and fall back to whichever provider succeeds if the other errors (e.g. HTTP 429 quota). CLI `isbn`/`search` now use the combined lookups.
- **Fixtures:** `fixtures/googlebooks_search_dune.json`, `fixtures/googlebooks_isbn_left_hand.json`.
- **Tests:** `blood test packages/metadata` → **4/4** (new path/encoding/year/cover URL/fixture parse/empty/malformed checks); live metadata via combined lookup still **11/11** (OpenLibrary fallback keeps online lookup working when Google Books rate-limits).
- **Limits:** Google Books unauthenticated quota can return 429; set `GOOGLE_BOOKS_API_KEY` for reliability. No Hardcover/Internet Archive/ISBNdb adapters yet; no provider-specific priority weighting beyond existing confidence.
