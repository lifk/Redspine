# 14 — Manga, Webtoons & Light Novels Architecture

**Status:** Locked design (2026-12-28) — executing in order: Phase 1 → Phase 2 → Phase 3  
**Related:** [ideas.md](../ideas.md), [08-roadmap.md](08-roadmap.md), [02-domain-model.md](02-domain-model.md), [16-blood-ecosystem-2026-12-28.md](../research/16-blood-ecosystem-2026-12-28.md)

## Locked Product Decisions (2026-12-28)

1. **One `Work` with ordered chapters inside** — for **both** Manga/Webtoons **and** Light Novels.
   - Regular books remain a single `Work` (with editions/copies/assets as before).
   - Manga, Webtoons, and Light Novels are modeled as one `Work` carrying a `media_kind` (`"book"`, `"light_novel"`, `"manga"`, `"webtoon"`) plus an ordered list of **chapters** (`work_chapter` table, optionally backed by an `asset_id` — CBZ/ZIP image archive, EPUB, or PDF).
   - This keeps the Library clean (one cover card per series, not 200 duplicate chapter cards) and works identically for local uploads, future ComicInfo imports, and Phase 3 source plugins.
2. **Primary reader mode: infinite scrolling.**
   - Vertical continuous scrolling is the default priority for Manga, Webtoons, and Light Novel chapters on phones and foldables.
   - Automatic seamless chapter-to-chapter transition ("Next chapter" inline boundary + continuous scroll prefetch) keeps momentum across long runs.
   - Traditional RTL/LTR paged manga mode and 2-page foldable spreads remain future optional toggles.
3. **Build order:** Phase 1 → Phase 2 → Phase 3 strictly in sequence.

## Blood Community Reuse (checked 2026-12-28 on Blood v0.0.25)

From [research note 16](../research/16-blood-ecosystem-2026-12-28.md) and GitHub:

| Project | Relevance | How to use |
|---|---|---|
| **`vinny/bloodread`** (v0.1.0, Blood 0.0.25) | Android reader for **CBZ/ZIP + `ComicInfo.xml`**, PDF, EPUB | Reference for CBZ zip entry sorting, `ComicInfo.xml` metadata extraction, and Android file patterns. |
| **`dallas-ng/bsoup`** (pure Blood, no caps, Blood 0.0.25) | Beautiful Soup 4 + Soup Sieve CSS selector port | Strong candidate for Phase 3 declarative source plugins (HTML/XML parse + CSS selectors without writing a parser from scratch). |
| **`anomalyco/psychoscript`** | Confined, resumable JS VM (`caps: []`) | Phase 3 escape hatch *only* if declarative descriptors + `bsoup` cannot express a dynamic source. Must re-verify against Blood v0.0.25 before adopting. |

*(No third-party plugin bundles or binary Mihon/LNReader compatibility.)*

## Phase 1 — Foundation (`media_kind` + Chapter Model)

- **Server DB (`packages/server/src/db.blood`):**
  - `work_metadata_meta` (or additive `work_media_kind` / migration table alongside existing catalog schema, avoiding breaking older snapshots) storing `work_id` → `media_kind` (`book` | `light_novel` | `manga` | `webtoon`, default `book`).
  - `work_chapter` table: `id`, `work_id`, `chapter_number` (REAL/sort key), `chapter_label` (e.g. `"Ch. 12"`, `"Vol. 3"`), `title`, `volume_number` (nullable), `asset_id` (nullable), `page_count` (INTEGER), `source_id` / `source_chapter_id` (nullable, reserved for Phase 3), `published_at` (nullable), `created_at`, `updated_at`.
  - `user_chapter_progress` table: `(user_id, chapter_id)` → `page_index`, `page_total`, `scroll_y` / `status` (`unread` | `reading` | `finished`), `updated_at`.
- **Server API:**
  - `media_kind` on work DTOs (`WorkView` / `WorkDetail`), editable via `PATCH /api/v1/works/{id}`, filterable via `GET /api/v1/works?media_kind=...`.
  - `GET /api/v1/works/{id}/chapters` — ordered chapter list with user reading progress and `next_unread_chapter_id`.
  - `POST /api/v1/works/{id}/chapters` — create/attach a chapter (admin/owner).
  - `PUT /api/v1/works/{id}/chapters/{chapter_id}/progress` — record chapter scroll/page progress.
- **Shared Client (`packages/client`):**
  - Real `media_kind` field on `Work` / `WorkInfo`, wired to the existing Library `All / Books / Light Novels / Manga / Webtoons` filter pills.
  - Book Detail shows a clean **Chapters** tab/section for `manga`, `webtoon`, and `light_novel` works with progress indicators and a **"Continue Ch. N"** / **"Start reading"** CTA.
  - Metadata edit allows setting `media_kind`.

## Phase 2 — CBZ Ingest, Infinite-Scrolling Reader & LN Lightbox

- **Server CBZ Ingest:**
  - Zip safety limits (path traversal, decompression bomb, max image count/bytes, allowed image extensions `.jpg/.jpeg/.png/.webp/.gif`).
  - Natural filename sort for pages + optional `ComicInfo.xml` parsing (title, series, writer, volume/number, summary) inspired by `vinny/bloodread`.
  - Auto-extract page 1 as cover when a work has no cover yet.
  - Page-serving endpoint with ETag/Cache-Control: `GET /api/v1/assets/{asset_id}/pages/{index}` (plus manifest `page_count` and natural dimensions so Android reserves exact aspect-ratio heights before decode to eliminate layout jump!).
- **Android Infinite-Scrolling Reader:**
  - Continuous vertical image strip for CBZ/Manga/Webtoon chapters with bounded LRU bitmap cache, prefetch ahead/behind, pinch-to-zoom, and seamless next-chapter boundary loading.
  - Smooth vertical continuous scroll for Light Novel EPUB chapters with **tap-to-zoom illustration lightbox**.
  - Live progress sync back to `user_chapter_progress` (`page_index` + `finished` threshold when reaching chapter end).

## Phase 3 — Declarative-First Source Plugins (from `ideas.md`)

- **Typed server-first Source API:** `manifest`, `search`, `latest`, `details`, `chapters`, `pages`.
- **Declarative descriptors first** (URL templates + CSS selectors via `bsoup` / JSON paths) feeding directly into `work_chapter` + blob store — zero JS VM needed for v1.
- **Safety:** SSRF protections, per-plugin host allowlists, rate limits, opt-in/off by default, recorded HTML/JSON fixture tests.
- **PsychoScript escape hatch:** only after verifying against Blood v0.0.25+ and confirming declarative descriptors hit a real blocker.
