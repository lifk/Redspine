# 04 — Reading, progress and sync

**Status:** working draft · 2026-12-22  
**Depends on:** [01-product](01-product.md), [02-domain-model](02-domain-model.md), [07-api-contract](07-api-contract.md).  
**Research input:** [04-sync-and-progress](../research/04-sync-and-progress.md), [02-android-readers](../research/02-android-readers.md).

This document is normative for anything that answers "what has been read?", "where am I?" and "how do two devices agree?". If another doc uses *current position*, *coverage*, *read set*, *finished* or *sync cursor* differently, this document wins.

---

## 1. What "read" means

Six quantities are kept distinct. Only three kinds of facts are stored; everything else is derived.

| Quantity | Definition | Stored or derived? |
|---|---|---|
| **Position** | Where one device last was in an asset's canonical coordinates, with a format locator for resume and a `reason` (`page_turn`, `jump`, `manual`, `import`, `open`). | Stored, **per device**. |
| **Resume point** | The HLC-newest position across the user's devices. | Derived. |
| **Max visited** | The furthest coordinate ever reported as a position, including jumps. Diagnostic only. | Derived. |
| **Coverage / read set** | The set of canonical units the user actually had visible, long enough to qualify, minus explicit unread/reset masks, plus anything re-read after the mask. | Derived from stored evidence + masks. |
| **Contiguous frontier** | Length of the read prefix starting at unit 0. | Derived. |
| **Furthest read** | Largest coordinate covered by evidence. | Derived. |
| **Activity** | Sessions, active time, pages/screens viewed, re-reads. | Stored as append-only sessions. |
| **Finished** | Explicit user decision (or an explicit manual mark). A suggestion may be shown, never auto-applied. | Stored, per-field LWW. |

**The jump rule (normative).** Navigating to a new place — slider, TOC, search result, link, footnote, bookmark, direct open, initial restore, reflow — records a **position** and **zero evidence**. Evidence is emitted only for canonical units that were inside the reader's visible viewport while the reader was in the foreground for at least the dwell threshold, or when leaving content that met the threshold. Therefore:

> *From a fresh book, jumping from the start to the last page adds zero read units. Skipping from page 10 to page 300 adds zero units for the skipped range. Coverage, contiguous frontier, furthest read and finished status are unchanged by the jump itself.*

This is stronger than "do not derive coverage from furthest position": even a page that is shown for 50 ms during a fast fling does not count.

**Terminology note.** Research doc 04 uses "edition" for the immutable file in its sync model. In Sanguine that object is an **Asset** (`asset_id`); an Edition is a bibliographic edition. Sync is always scoped to an asset. Different assets of the same work never share evidence: a PDF's pages and an EPUB's text are different coordinate spaces.

---

## 2. Canonical coordinate spaces

Every readable asset gets one coordinate space at ingest. Intervals are **half-open integer ranges `[start, end)` in `[0, coord_total)`**, serialized as two-element arrays `[start, end]`. Coordinates are 0-based; page numbers in UI and PDF locators are 1-based and converted at the boundary.

### 2.1 `fixed_pages` — PDF, CBZ, fixed-layout EPUB

- **Unit:** one page (PDF/CBZ page or fixed-layout spine item). `coord_total` is the page count. `coord_version` is `pdf_pages_v1`, `cbz_pages_v1` or `epub_fxl_v1`.
- **Mapping:** PDF/CBZ page `p` ↔ unit `[p−1, p)`. Readium PDF locators carry `locations.fragments = ["page=N"]`; the reader uses that page number. For fixed-layout EPUB, Readium assigns one position per spine item; position `p` (1-based) maps to unit `[p−1, p)`. `coord_total` for FXL is the number of linear spine items and is validated against Readium's position count on first open.
- **Counting policy:** a page qualifies when it has been the reader's current, at least 50%-visible page for `dwell_ms` (default 1000 ms [target]) while the reader is foreground. Two-page spreads are disabled by default for PDF in v1; if enabled, only the page named by the current locator is counted (conservative under-count; the second page is counted when it becomes current). Zoom, rotation and reflow do not change page identity.
- **Limits:** PDF text search, highlights, notes and TTS are not in v1 (Readium's PDFium adapter does not implement them; research 02). Page bookmarks are supported.

### 2.2 `epub_text` — reflowable EPUB

A reflowable EPUB has no stable pages: the same text is 240 "pages" at one font size and 410 at another. The canonical unit is therefore a **Unicode code point in a deterministic text model of the spine**, `coord_version = epub_text_v1`.

**Text model (`epub_text_v1`) — built by the server at ingest and reproduced by the reader in the WebView:**

1. Follow the OPF spine in reading order. For each spine item, parse its XHTML document and traverse the `<body>` text nodes in tree order, skipping text inside `script`, `style`, `noscript` and `template` elements. (Hidden text, footnotes, ruby annotations and generated CSS content are *included* if they are DOM text nodes; see limitations in §10.)
2. Normalize each text node independently: NFC Unicode normalization, then collapse every run of ASCII whitespace (space, tab, CR, LF, FF, vertical tab) to one U+0020 space. Do not trim inside a node; do not insert separators between nodes. (The normalization is applied to text nodes, not to rendered layout.)
3. Encode the node's text as Unicode scalar values (code points, not UTF-16 code units, not UTF-8 bytes). The spine item's **weight** is `max(1, number of code points)`. A spine item with no text after normalization gets weight 1 as a synthetic image/blank page; its single unit is `[0, 1)` in local coordinates.
4. Concatenate spine items in reading order. The asset's `coord_total` is the sum of weights. Global offset of local code point `i` in spine item `s` is `cumulative_weight[s] + i`.
5. Build a **manifest**: `{ "version": "epub_text_v1", "spine": [{ "index": s, "href": "...", "weight": w, "cumulative": c }], "total": N, "text_model_hash": "sha256:..." }`. The hash covers the version, each spine href and weight, and the SHA-256 of each spine item's normalized text. The server stores the manifest and exposes it in asset metadata; clients never upload a model.

**A read range is `[global_start, global_end)` over those code points.** Examples: a 300-page novel might have `coord_total ≈ 180,000` code points; reading one rendered page covers 1,500–2,500 contiguous units; skipping 200 pages leaves a 100,000-unit gap.

**How the reader maps a viewport to the model (Android, Readium):**

- `EpubNavigatorFragment.evaluateJavascript(script)` evaluates JS on the currently visible HTML resource (reflowable resources only) [verified in Readium 3.4.0 source, 2026-12-22]. A small injected script (loaded once per resource, plus on-demand calls) builds an index of the resource's text nodes and, for the current viewport, returns the first and last text-node positions whose `Range.getClientRects()` intersect the viewport rectangle. It normalizes the same way (`String.prototype.normalize("NFC")`, whitespace collapse) and counts code points to return local `[start, end)` plus the visible fraction.
- On opening a spine item, the client computes its normalized code-point length locally and compares it with the manifest's `weight`. If they differ, the client **stops emitting evidence for that asset**, records a diagnostic (`text_model_mismatch`, href, local vs manifest weight) and tells the user once that progress cannot be tracked for this book until the app is updated. It never guesses offsets.
- Global offsets are `cumulative[s] + local`. The local computation must handle text nodes split across DOM ranges, inline elements, links, ruby, generated whitespace, scrolled viewports and the end of a spine item. The exact algorithm is a reader-engine concern; the server-visible contract is the range + manifest + normalization version.

**Why not Readium positions as the canonical unit?** They are convenient and stable across devices for a fixed toolkit version, but they are synthetic 1024-byte chunks of archive-entry length, not semantic pages, and their numbering is toolkit-version dependent (research 02 §3, research 04 §3). They are still stored inside the resume locator and used for Readium's own progress display; they are never the union key. A future Readium upgrade cannot change what the user has read.

### 2.3 Model construction at ingest

- **EPUB:** server parses `META-INF/container.xml` → OPF → spine → XHTML, computes weights and the manifest, detects fixed layout (`rendition:layout=pre-paginated`) and DRM. If a reflowable EPUB's spine/XHTML cannot be parsed into a text model, the staged import fails with `text_model_failed` and stays in quarantine/review; it is not added as a readable asset. The M1 corpus includes malformed/sparse/large-chapter EPUBs to keep this gate honest.
- **PDF:** page count from the PDF parser (must match the PDFium navigator's page count; checked as `coord_total` vs reader page count in S3). If the PDF is encrypted/DRM or page count cannot be determined, import fails with a clear code.
- **CBZ:** page count = number of image entries in a stable order verified against Readium's ImageNavigator in the CBZ spike; CBR is unsupported in v1.
- **FXL EPUB:** spine length = number of linear spine items; the client validates it against Readium's one-position-per-spine-item count.

If any model step fails, the asset is **not** given a coordinate space and cannot be imported as ready. This is deliberate: an asset without a canonical space would silently degrade truthful progress.

---

## 3. Evidence, masks and completion

### 3.1 Stored facts

- **Evidence** (`read.evidence` op): `{asset_id, ranges: [[s,e],...], source: "page_view"|"manual"|"import", hlc, session_id?, layout_fingerprint?}`. Append-only; union-only. `source=manual` is an explicit "mark this range read" action; `import` is an explicit migration mark; neither is inferred from a percentage.
- **Mask** (`read.mask` op): `{asset_id, ranges: [[s,e],...] | whole: true, kind: "unread"|"reset", hlc}`. A mask hides evidence at covered points whose `(hlc, device_id, op_id)` key is **less than or equal to** the mask's key. Evidence with a newer key is visible again. A whole-book reset is `whole: true` over `[0, coord_total)`.
- **Position** (`position.update` op): `{asset_id, locator, reason, progression?, hlc}` stored per `(user, asset, device)`. Never evidence.
- **Reading state, annotations, collections, sessions:** §5.

**Derived read set:** for every point, it is covered iff there exists evidence covering it with key greater than every mask covering it. Implementation materializes `read_interval` (sorted, disjoint, non-adjacent intervals) plus the HLC-granular segments needed to apply future masks correctly; raw evidence/masks stay in the op log and an archive table for auditing. `asset_progress` stores `coord_space`, `coord_version`, `coord_total`, `covered_units`, `contiguous_frontier_end`, `furthest_read_end`, `max_visited_end`, `suggested_finish`, and derived timestamps. All of these are recomputed in the same transaction as the op that changes them.

### 3.2 Counting policy (what qualifies as evidence)

The reader exposes a tracking controller (§4) that samples the visible canonical range `V(t)` while the reader screen is in the foreground and its content is actually displayed (not covered by a modal or a full-screen system dialog).

- A reflowable **code point** accumulates visible time while it is inside `V(t)`. It qualifies once its accumulated visible time reaches `dwell_ms` (default 1000 ms [target]); qualifying units are emitted as evidence ranges. Time while the reader is backgrounded or the screen is off does not accumulate. A reflow/layout change **resets the current viewport's accumulation** because visibility has changed; it does not itself emit evidence.
- For **fixed pages**, the current page qualifies after `dwell_ms` of being at least 50% visible (or the navigator's settled current page in single-page mode). Emit `[p−1, p)`. A page that is merely traversed in a fling for less than `dwell_ms` does not qualify.
- **Position updates** are sent on every settled navigation (page turn, jump, TOC, search, initial restore) with reason `page_turn` or `jump` (etc.), regardless of evidence. They contain no ranges.
- **Opening, restoring, programmatic goto, font/theme/rotation changes, and re-layout** never emit evidence directly. After reflow, the user must dwell on the new viewport for its units to qualify.
- A `page_view` evidence op may be held in memory until the page is left, the reader becomes hidden, or a flush interval elapses; evidence survives process death only after it has been written to local Room/outbox. The controller flushes at least every 2 s after a qualification [target] and on pause/stop.

The dwell threshold is a policy, not metaphysical truth. It is exposed as an advanced reader setting (500 ms / 1 s / 2 s) and recorded in diagnostics; changing it affects future evidence only. Fast skimming may under-count; accidental long stays may over-count. Coverage is evidence, not a claim of comprehension.

### 3.3 Worked examples (normative)

Let a PDF have 320 pages, `coord_total = 320`.

| Action | Evidence added | Read set after | Current (device A) | Finished |
|---|---|---|---|---|
| Open at page 1, read 4 s, turn to page 2 | `[0,1)` | `[0,1)` | p. 2 | unchanged |
| Read sequentially to page 10 | `[1,10)` | `[0,10)` | p. 10 | unchanged |
| Drag slider to page 289 (90%), dwell 2 s, then read to 320 | `[288,320)` | `[0,10) ∪ [288,320)` = 42 units = 13.1% | p. 320 | unchanged (suggestion may appear) |
| Swipe back to page 288, dwell 2 s | `[287,288)` | adds page 288 | p. 288 | unchanged |
| Mark pages 1–10 unread at HLC t | mask `[0,10)` at t | `[288,320)` + page 288 (if its evidence is newer than t? no: mask only covers 0–10) = `[287,320)` | p. 288 | unchanged |
| Re-read page 2 after t | evidence `[1,2)` at HLC > t | `[1,2) ∪ [287,320)` | p. 2 | unchanged |

For an EPUB, the same sequence in text offsets yields the same pattern: page 1 at font size A covers `[0, 1800)`; after increasing font size, the same passage may be pages 1–3 covering `[0, 1800)` again (no new evidence on reflow); the jump covers only its destination units once dwelled.

### 3.4 Finished and suggestions

- `finished` is an explicit field in `reading_state` (`status = finished` + `finished_at`). Only a user action sets it. Marking finished is allowed at 0% coverage (e.g. read the paperback) and is never undone automatically.
- `suggested_finish` is derived: true when the final canonical unit is covered and `covered_units / coord_total ≥ 0.95` (threshold configurable per server/user) and status is not already finished. The reader shows a non-modal "You've reached the end — mark as finished?" prompt. Ignoring it changes nothing; swiping to the last page never sets it.
- Status may also be `reading`, `paused`, `dnf`, or `unread`; status changes are explicit user actions. Reading evidence alone never changes status (a user may read a chapter and still consider the book "unread"; UX may offer to set `reading` when opening a downloaded book, default yes, never silently `finished`).

---

## 4. Evidence capture in the reader

### 4.1 Inputs

The Android reader's `TrackingController` receives:

1. `ReaderVisible(active: Boolean)` — reader resumed and content unobscured; pauses accumulation when the app is backgrounded, screen is off, or a full-screen dialog covers content.
2. `CurrentLocator(locator, reason, isSettled)` — from Readium's `currentLocator` flow, annotated with the navigation intent from the reader controller (`page_turn` or `jump`). Swipe/tap next/previous and volume keys are `page_turn`; TOC, search, scrubber, link, bookmark, footnote, initial open, and restores are `jump`.
3. `VisibleRange(start, end, spineIndex, layoutFingerprint)` — canonical units currently visible; for EPUB from the JS bridge; for PDF/CBZ from the current page and visibility fraction.
4. `LayoutChanged` — font, margins, theme that affects layout, orientation, viewport size, scroll/paginated mode, or WebView reflow; resets accumulators for the current viewport.
5. `Flush(reason)` — page boundary, pause, hide, periodic timer.

### 4.2 Algorithm (paginated mode)

1. On page settle, set `visible = V`, reset `visibleSince = now`; do not emit evidence yet. For a jump, send a `position.update` with reason `jump` (immediately; small and useful for resume). For a page turn, send `position.update` with reason `page_turn`.
2. After `dwell_ms` of uninterrupted visibility, mark the units in `V` qualified; for a completely visible page, `V` is the page's full canonical range. For partially visible content (edge of a scroll, cut-off page), only visibly rendered code points accumulate.
3. On leaving the page (page turn, jump, close, hide), flush qualified units as one `read.evidence` op with the ranges and `session_id`; then start the next page's timer. If the page was visible for less than dwell, flush nothing for it.
4. On a **layout change**, do not flush unqualified units. Qualified units from before the change may already have been flushed (or are flushed as qualified for the old layout, with their canonical ranges which are layout-independent). Reset the timer for the new layout; the new viewport must dwell again. A reflow of a page that was already qualified contributes no new units unless the new viewport exposes code points that were not visible before.
5. On `Flush`, emit qualified-but-unflushed ranges.

**Scroll mode:** the same exposure rule applies continuously. The controller samples `V(t)` at 250 ms [target] intervals (or on scroll-idle) and accumulates visible time per canonical unit; when a unit reaches `dwell_ms`, it joins the pending qualified set, flushed at page/chapter boundaries, scroll idle, pause, or the 2 s timer. Fast flings do not accumulate enough visible time. Reflow during scroll resets accumulation. Scroll tracking is conservative and is validated on the S1 corpus; paginated mode is the reference mode.

### 4.3 EPUB JS bridge (Android-specific)

- On each reflowable resource load, Kotlin calls an injected JS helper through `EpubNavigatorFragment.evaluateJavascript` (or a registered `JavascriptInterface`) to build a text-node offset index for that resource using the `epub_text_v1` normalization. The script is bundled in the app, not loaded from the book.
- For the current viewport, JS collects text ranges intersecting the WebView viewport (excluding fully clipped or `display:none` content), and returns `{spineIndex/href, localStart, localEnd, visibleFraction, layoutFingerprint}` in code points. Kotlin validates `localLength == manifest.weight` for the resource; mismatch disables evidence for the asset (diagnostic + user notice) and never guesses.
- JS must not trust book-provided scripts; EPUB content scripts are disabled by Readium's sandboxed WebView configuration (verify in S1). No book data is eval'd.
- Performance: index computation is O(text nodes) once per resource load and cached; per-page range query should stay under a frame or two on the reference device, or be sampled on idle [target < 16 ms on 90% of pages; measured in S1].

### 4.4 Format locators (resume and anchoring)

Positions and annotations carry a **Readium Locator** JSON (or an equivalent PDF/CBZ locator):

- EPUB: `href`, `type`, `title?`, `locations` (`fragments`, `progression`, `position`, `totalProgression`, `partialCfi?`, `domRange?`, `cssSelector?`), `text` (`before`, `highlight`, `after`) when available.
- PDF: `href`, `type`, `locations.fragments = ["page=N"]`, optional `progression`; highlights later add normalized quads on the page.
- CBZ: href/page index, position.

The locator is for **resume, navigation and re-anchoring**, not for set algebra. Reflow or toolkit upgrades may change its numbers; the canonical range stays valid. Locator JSON is stored losslessly (schema version field `v: 1`).

---

## 5. Positions, state, annotations, collections, sessions

### 5.1 Positions and resume

- Each device has its own latest position per asset: `(user_id, asset_id, device_id) → {locator, reason, hlc, updated_at, seq}`. A new op from a device replaces that device's position iff its `(hlc, op_id)` is newer than the stored one. A stale offline push can never erase a newer position from another device because it never touches that device's row.
- **Resume point** = position with the greatest `(hlc, device_id, op_id)` across the user's devices, preferring positions on the asset currently opened. The library "Continue" action uses the resume point.
- **Divergence handling:** when opening a book, if the local device has unsynced page turns or the remote resume point changed since this device last observed it, the reader does not silently jump. It offers "Continue from this device (p. X)" / "Jump to latest (other device, p. Y)". The chosen action is a normal `position.update`. While actively reading, a remote position arriving never moves the page under the user.
- **Physical page** (`reading_state.physical_page`) is a user-entered display value for physical copies; it never contributes evidence.
- Interop imports (later: KOSync/Kobo/OPDS Progression) create positions with `reason = import`, never evidence.

### 5.2 Reading state

Fields: `status` (`unread|reading|paused|finished|dnf`), `rating` (1–5), `notes`, `started_at`, `finished_at`, `physical_page`. Each is an independent LWW register keyed by `(hlc, device_id, op_id)`, updated via `reading_state.patch` ops that carry only the changed fields and their HLC. `finished` transitions set/clear `finished_at` coherently in the same op. No coverage or percentage field is writable here.

### 5.3 Annotations

An annotation is `{id (client UUIDv7), asset_id, kind: "highlight"|"note"|"bookmark", anchor, range?: [s,e], quote?, note?, style?, chapter_title?, deleted: false, field_hlc: {...}, base_seq, created_at, updated_at}`.

- **Anchor selectors (stored together, additive):**
  - EPUB highlight: canonical `[s,e]` + Readium locator(s) for start/end with `partialCfi` and/or `domRange` when available + text quote/context (Readium `text.before/highlight/after`) + chapter/title. Selection in Readium 3.4 returns locator with text context, not CFI/offsets; the app computes canonical range via the JS bridge and captures CFI/DOM range separately (S2).
  - EPUB bookmark/note: locator + optional canonical range (bookmark points are a position, `range` may be a single unit or absent).
  - PDF/CBZ: page (and normalized quadrilateral rectangles for highlights, later); bookmarks are page + optional label.
- **Per-field LWW:** `note`, `style`, `anchor`/`range`/`quote`, and `deleted` are separate LWW registers keyed by `(hlc, device_id, op_id)`. Editing a note on one device and a colour on another merges both. Each patch op includes `base_seq` = the user's sync cursor observed when the edit was made.
- **Delete vs edit:** deleting sets the `deleted` register (tombstone) with HLC. A non-delete patch whose `base_seq` is **older than** the tombstone's `seq` is a concurrent edit: the annotation stays deleted and the incoming edited fields are preserved as a **conflict copy** (new annotation ID, same asset/anchor, note prefixed with a marker or flagged `conflict_of`), returned in the push result (`conflict_copy_id`) and delivered by pull. A patch with `base_seq ≥ tombstone.seq` is a causal restore and clears `deleted`. This prevents zombie highlights while never losing the user's words.
- **History:** losing field values are kept in `annotation_history` for 30 days [target] and in the compacted snapshot only as conflict copies/tombstones; the annotation list shows current state. Restoring an older value is a normal patch.
- **Asset immutability:** annotations are tied to `asset_id` + SHA-256. A replacement file is a new asset with no inherited annotations; a later optional "re-anchor by quote" operation validates against the new text and marks failures `unresolved` rather than guessing.
- **Export (later):** JSON/CSV/Markdown export derives from current annotations + chapter titles; v1 includes a copy/share action per annotation.

### 5.4 Collections

Collections are personal. Each collection has LWW metadata (`name`, `description`, `sort_order`, `deleted`) and per-work membership registers `(collection_id, work_id) → {present, position, hlc, device_id, op_id}`. Ops: `collection.upsert`, `collection.delete`, `collection.item.set` (`present: true|false`, `position`), delivered as `collection` and `collection_item` state in snapshots/pulls. Ordering is by `position` ascending, ties by `work_id`; fractional ranks/spaced integers are an implementation detail. A deleted collection keeps tombstones for its items so a stale offline add is ignored (tombstone key comparison) rather than resurrecting it.

### 5.5 Sessions and stats

- The client creates a session UUID when the reader becomes active; it accumulates `active_ms` only while reader content is visible and foreground, records `started_at`, `ended_at` (with local timezone offset for each boundary), `asset_id`, `device_id`, `units_seen` (units that qualified during the session, informational), `layout_fingerprint` optional. It emits `session.record` at session end, or chunks every 10 minutes [target] with distinct UUIDs.
- Sessions are append-only, idempotent by UUID, accepted late regardless of cursor. Server validation flags `ended_at < started_at`, durations > 24 h, overlaps > 5 min with an existing session as `flagged` (kept, excluded from totals, visible in diagnostics) rather than dropped.
- **Stats definitions:** active time = sum of non-flagged `active_ms`; books finished = status transitions to `finished`; reading days use the captured local timezone; per-book coverage uses the read set; "pages read" is shown for fixed-page assets only. For reflowable EPUB, stats show time, sessions and canonical units or covered percentage — never an invented page count. Daily/weekly aggregates are caches keyed by `computed_through_seq`, recomputed from evidence + sessions, never merged by addition across devices.

---

## 6. Sync protocol

### 6.1 Logs, sequences and identity

Two append-only logs with separate cursors:

- **Personal ops log**, one sequence per user: `(user_id, seq)` monotonically increasing, assigned by the server in the same transaction that validates and stores the op. `seq` is the sync cursor. It contains every accepted personal op (positions, evidence, masks, annotations, reading state, collections, sessions). Rejected ops get no seq and are not in the log.
- **Catalog log**, global: `catalog_seq` for shared catalog changes (work aggregates and reference data revisions), described in §6.5.

Rules:

- Every op has a client-generated UUIDv7 `op_id`; `(user_id, op_id)` is unique forever (at least for the retention horizon; we retain processed IDs with their original result indefinitely, compacted separately). A replay returns `duplicate` with the original seq; same `op_id` with a different type/payload is rejected `op_id_conflict`.
- Every op has an `hlc` generated by the client and optional `base_seq` = the last personal seq the client had applied when creating the op.
- **HLC** format: `{physical_utc_ms}-{counter_4_hex}-{device_id_first_8_hex}`, e.g. `1797932400123-0000-019b5c30`. A device advances its clock on send and on every `server_hlc` received: `l' = max(l, server_hlc)`, physical = max(wall_ms, l.physical), counter increments on equal physical. Comparison is lexicographic on `(physical, counter, device_id)`; ties include `op_id`. Clients treat HLC strings as opaque, generated only by their HLC library.
- If an incoming op's HLC physical component is more than **24 h ahead** of server time, the server rejects it as `clock_out_of_range` (`retryable: true`) and returns `server_time` + `server_hlc`; the client resets its HLC physical component to server time, regenerates HLCs for unsent ops and retries. Skew under 24 h is accepted and recorded (`hlc_skew_ms` diagnostics). Server receive time and client HLC are stored separately.
- **Batching:** max 500 ops or 1 MiB per push [target]; server enforces and returns `413 batch_too_large` with `max_ops`/`max_bytes`.
- **Push processing:** one write transaction validates the device (belongs to the authenticated user, not revoked), processes ops in order, dedupes by `op_id`, applies each under its merge rule, appends accepted ops with consecutive per-user seqs, updates materialized state, and records results. Partial acceptance is expected: accepted/duplicate ops leave the outbox; retryable rejected ops stay; non-retryable rejected ops move to a visible dead-letter list. **A rejected progress op never invalidates previously accepted evidence.**

### 6.2 Operation types

| `type` | Payload (inside `payload`) | Merge / notes |
|---|---|---|
| `position.update` | `asset_id`, `locator`, `reason`, `progression?`, `total_progression?` | Per-device LWW by `(hlc, op_id)`; never touches evidence or other devices. |
| `read.evidence` | `asset_id`, `ranges`, `source` (`page_view`, `manual`, `import`), `session_id?`, `layout_fingerprint?` | Append-only; ranges validated against `[0, coord_total)` (invalid → reject `range_out_of_bounds`, not clamp); union into read state considering masks. |
| `read.mask` | `asset_id`, `ranges` or `whole: true`, `kind` (`unread`, `reset`) | Masks evidence with key ≤ mask key; never deletes raw evidence; whole reset covers `[0, coord_total)`. |
| `annotation.create` | `annotation_id`, fields (`kind`, `anchor`, `range?`, `quote?`, `note?`, `style?`, `chapter_title?`) | Creates if unseen; duplicate create with same op_id is idempotent; colliding annotation ID from a different op is rejected as `annotation_id_conflict`. |
| `annotation.patch` | `annotation_id`, `fields` (only changed fields), `base_seq` | Per-field LWW; tombstone conflict-copy rule (§5.3). |
| `annotation.delete` | `annotation_id`, `base_seq` | Sets tombstone; concurrent edits become conflict copies. |
| `reading_state.patch` | fields (`status?`, `rating?`, `notes?`, `started_at?`, `finished_at?`, `physical_page?`) | Per-field LWW; server applies finished/finished_at coherence. |
| `collection.upsert` / `collection.delete` | `collection_id`, fields | Collection metadata LWW; delete sets tombstone. |
| `collection.item.set` | `collection_id`, `work_id`, `present`, `position?` | Per-item LWW; ignored if collection is deleted with a newer tombstone. |
| `session.record` | `session_id`, `asset_id`, `started_at`, `ended_at`, `active_ms`, `units_seen?`, `layout_fingerprint?`, timezone offsets | Append-only idempotent by `session_id`; flagged anomalies kept. |

Every payload's `asset_id`/`collection_id` is authorized against the authenticated user's snapshot; unknown or deleted assets are rejected (`asset_not_found` / `collection_not_found`, non-retryable). `anchor` JSON is opaque to the server except for size validation and asset consistency; the client validates anchors when rendering.

### 6.3 `POST /api/v1/sync/ops`

Request:

```json
{
  "device_id": "019b5c30-1111-7000-8000-000000000001",
  "log_epoch": "8f1c2d9e-6a4b-4f0e-9f3d-2c1b0a998877",
  "ops": [
    {
      "op_id": "019b5c31-2222-7000-8000-000000000010",
      "type": "position.update",
      "asset_id": "019b5c2a-3333-7000-8000-000000000020",
      "hlc": "1797932400123-0000-019b5c30",
      "base_seq": 412,
      "payload": {
        "locator": { "href": "OEBPS/ch05.xhtml", "type": "application/xhtml+xml", "locations": { "position": 148, "progression": 0.37, "totalProgression": 0.31 }, "text": { "before": "", "highlight": "", "after": "" } },
        "reason": "page_turn",
        "progression": 0.31
      }
    },
    {
      "op_id": "019b5c31-2222-7000-8000-000000000011",
      "type": "read.evidence",
      "asset_id": "019b5c2a-3333-7000-8000-000000000020",
      "hlc": "1797932400450-0000-019b5c30",
      "base_seq": 412,
      "payload": { "ranges": [[61120, 62810]], "source": "page_view", "session_id": "019b5c31-3333-7000-8000-000000000030", "layout_fingerprint": "a17c9e2b" }
    }
  ]
}
```

Response `200`:

```json
{
  "accepted": [{ "op_id": "019b5c31-...-0010", "seq": 413 }, { "op_id": "019b5c31-...-0011", "seq": 414 }],
  "duplicates": [],
  "rejected": [],
  "conflict_copies": [],
  "server_seq": 414,
  "server_hlc": "1797932400500-0000-00000000",
  "server_time": "2026-12-22T10:20:00.500Z",
  "log_epoch": "8f1c2d9e-6a4b-4f0e-9f3d-2c1b0a998877"
}
```

- `accepted` and `duplicates` both mean "remove from outbox". Duplicates include their original `seq`.
- `rejected` entries: `{op_id, code, retryable, detail?}`. Retryable codes: `clock_out_of_range`, `temporarily_unavailable`; everything else is permanent for that op (client dead-letters it and surfaces a diagnostic). `conflict_copies` lists any created conflict copy IDs for concurrent edit-vs-delete.
- Batch-level `Idempotency-Key` is accepted; per-op `op_id` is the durable idempotency mechanism.
- Push and pull are independent: a client may push when pull fails, and must push before pulling on reconnect so its own ops are included in state.

### 6.4 Pull, snapshot and catalog sync

**`GET /api/v1/sync/ops?after=<seq>&limit=<n>&types=<csv?>`**

- Returns `{ "ops": [{ "seq", "op_id", "type", "asset_id?", "collection_id?", "annotation_id?", "session_id?", "hlc", "base_seq", "payload", "server_received_at" }], "next_cursor", "has_more", "min_retained_seq", "log_epoch", "server_hlc", "server_time" }` in ascending `seq` order, only ops with `seq > after`.
- `next_cursor` is the last returned `seq` (or `after` when empty). It advances only over a contiguous returned range; new ops written during pagination have higher seqs and appear later.
- If `after < min_retained_seq - 1` (i.e., some op after the client's cursor was compacted away), return `410 cursor_expired` with `{ "code": "cursor_expired", "snapshot_seq": S, "min_retained_seq": S+1 }`. The client installs a snapshot and replays its outbox; it never guesses missing ops. (With no compaction, `S = 0`, `min_retained_seq = 1`, and `after = 0` is valid.)
- `types` optionally filters returned ops (e.g. only `read.*`), but cursor semantics are unchanged: the client must not advance `next_cursor` past filtered-out ops unless it does not need them. In v1 Android pulls all types; the filter is for diagnostics/admin.

**`GET /api/v1/sync/snapshot`** (personal + catalog baseline, `ETag` supported)

Returns one consistent database snapshot at `snapshot_seq` (personal) and `catalog_seq`:

```json
{
  "snapshot_seq": 412,
  "catalog_seq": 2087,
  "min_retained_seq": 1,
  "log_epoch": "8f1c2d9e-6a4b-4f0e-9f3d-2c1b0a998877",
  "server_time": "2026-12-22T10:20:00.000Z",
  "server_hlc": "1797932400000-0000-00000000",
  "catalog": { "works": [WorkDetail...], "genres": [GenreNode...], "genres_revision": 7, "total_works": 512 },
  "personal": {
    "reading_states": [ ... ],
    "positions": [ { "asset_id", "device_id", "locator", "reason", "hlc", "seq" } ],
    "read_state": [ { "asset_id", "covered_units", "ranges": [[s,e]], "masks": [{ "ranges": [[s,e]], "hlc" }], "contiguous_frontier_end", "furthest_read_end", "max_visited_end" } ],
    "annotations": [ Annotation... ],
    "annotation_conflicts": [ Annotation... ],
    "collections": [ { "id", "name", "description", "sort_order", "deleted_at", "items": [{ "work_id", "position" }] } ],
    "sessions": [ Session... ],
    "daily_stats": [ { "local_date", "timezone_offset_minutes", "active_ms", "sessions", "units_added", "computed_through_seq" } ]
  }
}
```

- Installing a snapshot replaces local mirror state in **one Room transaction**, sets `ops_cursor = snapshot_seq`, `catalog_cursor = catalog_seq`, `min_retained_seq` and `log_epoch`, and preserves the outbox and pending scans. The client then pushes its outbox (dedupe safe) and pulls ops/catalog after the cursors.
- Large-library compression is mandatory; JSON is gzip/br. If measurements show snapshots too large, the endpoint can add paginated sections without changing cursor semantics (not needed at D1 by estimation; measure in M3).
- `If-None-Match` returns `304` when nothing changed for that user and catalog.

**`GET /api/v1/sync/catalog?after=<catalog_seq>&limit=<n>`**

Shared catalog changes since a catalog cursor: `{ "changes": [{ "catalog_seq", "type": "work", "id": "<work_id>", "op": "upsert"|"delete", "revision", "data": WorkDetail|null }], "next_cursor", "has_more", "min_retained_catalog_seq", "genres_revision", "log_epoch" }`. Entries are ordered by `catalog_seq`; an `upsert` carries the current `WorkDetail` (same shape as snapshot). Multiple changes to the same work may appear as multiple entries; applying them in order is idempotent. When `genres_revision` differs from the client's stored value, the client fetches `GET /genres` and replaces the local tree. Deletions carry `op: "delete"` and `data: null`. If `after < min_retained_catalog_seq - 1`, return `410 cursor_expired` and the client re-snapshots the catalog.

**`GET /api/v1/sync/status`** (optional convenience): `{ "personal_seq": latest, "catalog_seq": latest, "min_retained_seq", "min_retained_catalog_seq", "log_epoch", "server_time", "server_hlc" }`.

**Derived read-only views** (not write paths):

- `GET /api/v1/works/{work_id}/reading` → per-user reading state, derived coverage summary, per-asset read state and per-device positions for the app/admin.
- `GET /api/v1/annotations?asset_id=&work_id=&kind=&cursor=` → current annotations (no history) for the caller.
- There is no `PATCH reading` REST endpoint in v1: all personal writes use `POST /sync/ops`, including the web admin (which calls the same service). This keeps one merge path.

### 6.5 Catalog log

Catalog mutations (`catalog` service) append a `catalog_log(catalog_seq INTEGER PRIMARY KEY AUTOINCREMENT, entity_type='work', entity_id, op, revision, changed_at)` row in the same transaction. Any change to a work's editions, copies, assets, contributors, series, identifiers, genres or tags appends an upsert for that work (work aggregate `revision` increments). Genre tree changes bump a single `genres_revision` and are fetched via `GET /genres`. Genres, tags and works are shared; collections are personal and live in the ops log. Catalog history is compacted only by resetting the snapshot epoch (rare; admin action), reported as `min_retained_catalog_seq`.

### 6.6 Compaction and retention

- A periodic job (nightly, or when a user's ops exceed a threshold [target 10,000 ops or 30 days]) compacts a user's log: materialize `snapshot_seq = S` (current state including read sets with HLC segments, masks, tombstones, conflict copies, per-device positions, latest annotations, collections, sessions folded into daily aggregates + recent sessions), store it as the new base snapshot, move compacted raw ops to `op_archive`, delete ops with `seq ≤ S` from the live log, and set `min_retained_seq = S + 1`. Processed `op_id`s and their results stay in `processed_op` (or an ID index) so replays remain duplicates after compaction.
- Snapshots always include tombstones for deleted annotations and collections (within the retention window; older tombstones may be dropped only with the next full snapshot epoch and then handled by ID collision rejection). Losing annotation history beyond retention is dropped from snapshots; conflict copies survive as normal annotations.
- Installing a snapshot at `S` then pushing an outbox op that the server already accepted before `S` returns `duplicate`; no double-count.
- Raw evidence and masks in `op_archive` are retained for audit/export (configurable, default 1 year [target]); `read_state` in snapshots already encodes their effect on coverage and masks.

---

## 7. Interop with other readers (later, not v1)

KOSync (KOReader), Kobo sync and OPDS Progression are **position-only** protocols. A future adapter translates their reads/writes into `position.update` ops with `reason = import` or `sync`, and never manufactures evidence from a percentage, xpointer or page index. A user migrating from KOReader gets a resume point, not retroactive coverage; the UI must say so and offer an explicit "mark as read" tool (`read.evidence` with `source = manual`). This is deliberately out of v1 (doc 01).

---

## 8. Offline and conflict scenarios (normative outcomes)

| Scenario | Expected outcome |
|---|---|
| Fresh book, jump from start to 90%, dwell at destination, then read to end | Coverage only at destination onward; no earlier units; finished unchanged. |
| Device A reads units 1–20, device B offline reads units 41–60; both sync | Read set = 1–20 ∪ 41–60; frontier 20; gap visible; both positions kept; resume = HLC-newer one. |
| Device A has unsynced page turns, opens a book after B synced a newer position | Prompt "Continue here / Jump to latest"; no automatic jump; choice is a position op. |
| 200 offline page turns pushed; response lost; retry same ops | All returned as `duplicates` with original seqs; no double coverage/session. |
| Font size, theme, rotation or screen size changes mid-page; reading continues | No evidence from reflow; visible new viewport qualifies after dwell; already covered code points stay covered. |
| Jump via slider/TOC/search/link/footnote/bookmark, no dwell | Position op only; zero evidence added. |
| Back button / browser-style history back to a previously visited page, then dwell | Position op; evidence for newly visible units only after dwell; no gap fill between unrelated positions. |
| User marks a chapter unread; later re-reads part | Mask hides evidence with key ≤ mask; newly read units reappear; raw history retained. |
| Two devices edit different fields of one highlight | Both fields merge; same field → higher HLC wins, tie by device/op; losing value kept in history. |
| A deletes a highlight; B offline edits its note and syncs later | Highlight stays deleted; edited content becomes a conflict copy; B is told. |
| App killed after local Room commit before send | Local state + outbox survive; push on next run; no duplicates. |
| Device offline for months; ops compacted past cursor | Pull returns `410 cursor_expired`; client installs snapshot, keeps outbox, pushes; server dedupes; final state equals always-online state. |
| EPUB spine has an image-only item | Synthetic unit counts as the page; visible image item maps to that unit; no division-by-zero. |
| Replacement file for a work (new SHA) | New asset, empty evidence/annotations; old asset history stays under old id. |
| Server clock/data restored from backup | Clients with cursors ahead of the restored log get `409 epoch_mismatch` (push) or `410 cursor_expired` (pull); they resnapshot, keep their outbox, and re-push; ops not present in the restored log are accepted, while any merged into the snapshot return `duplicate`. |

**Log epoch.** Each server log has a random `log_epoch` UUID (regenerated on restore/rebuild) included in snapshot, pull, catalog and status responses and required in the body of every push. After a restore that loses ops, the epoch changes; clients refuse to advance cursors across epochs and resnapshot while keeping their outbox. Push with an old epoch returns `409 epoch_mismatch` with the new epoch; the client resnapshots then re-pushes. This closes the backup/restore hole that plain seq cursors leave.

---

## 9. Testing and fuzzing (must pass before v1)

| Area | Requirement |
|---|---|
| Skip invariant by entry point | For TOC, slider, search, link, footnote, bookmark, history, direct open, restore and re-layout: zero evidence, read set unchanged, finished unchanged. Tested at controller level and in the reader instrumentation. |
| Convergence fuzz | 500 random ops across 5 simulated devices, delivered under 100 random duplicate/reorder/partial-failure schedules; every client and server snapshot produce the same canonical state hash; duplicates never change counts. |
| Cursor algebra | Concurrent writes during pagination deliver each op exactly once; `next_cursor` never skips; 410 iff ops after cursor are compacted; snapshot-at-S + ops > S equals full replay at every S, including while compaction runs; epoch mismatch forces resnapshot. |
| Reflow equivalence | Same passage read under ≥ 6 layouts (font sizes, line heights, two screen sizes, portrait/landscape, one/two columns, mid-page font change): canonical covered ranges and coverage percentage identical; rendered turns may differ; reflow itself adds zero evidence. |
| Range algebra fuzz | Random valid/invalid/reversed/zero-length/adjacent/out-of-bounds ranges, Unicode code points, CJK, combining marks, emoji surrogate pairs, range at last code point, zero-text spine items; union/mask equals reference implementation; never splits a scalar; invalid op rejected, never clamped. |
| Text model parity | Server (Go) and Android JS normalization produce identical per-spine weights/hash for a corpus of 50+ EPUBs including entities, inline markup, ruby, whitespace-heavy HTML, image-only spines, malformed/unsupported files; mismatch disables evidence and is surfaced. |
| Locator fallback / anchors | Remove IDs, alter DOM, whitespace; re-anchor by quote/context or mark `unresolved`; never silently jump to a wrong occurrence; repeated anchoring stable. |
| Pagination/toolkit migration | Recalculate Readium positions after a toolkit upgrade: canonical read sets and locators still valid for resume; PDF locators migrated if needed. |
| PDF/CBZ pages | Jump 1→500, read 500–505: read set exactly 500–505; zoom/rotation no change; first/last page; spreads conservative; corrupt archive doesn't mark pages. |
| Annotation concurrency | Concurrent field edits, note-vs-delete, delete/restore, identical phrases at different locations, 100-way duplicate create; no duplicate IDs, no resurrection, conflict copies preserved. |
| Outbox crash matrix | Kill before commit, between commit and outbox insert (must be one transaction), after insert before send, after server commit before response, during snapshot install: every surviving mutation reaches server once; acknowledged ops never reappear. |
| Clock fuzz | Skew ±7 days, HLC drift, far-future (>24 h) rejection/reset, DST/leap/timezone travel; convergence unaffected; stats attribute to captured local day or flag. |
| Stats invariants | Incremental apply = snapshot install = full recompute; `0 ≤ coverage ≤ total`; active time non-negative; re-reads add activity not coverage; finished never true solely from jumps; no double-count. |
| Isolation/security | User A's ops never visible to B; `op_id` collision across users independent; revoked device rejected; anchor/quote payload sanitized and size-limited; snapshot auth on every section; no secrets in logs. |
| Migration/import | Imported KOSync/Kobo positions are `reason=import`; zero inferred evidence; explicit mark-read uses `source=manual`; provenance retained. |

Golden vectors for skip, reflow, range algebra and convergence are checked into `contracts/reading/` and shared by Go tests, Android unit tests and any Blood port. A design change to coordinates, masks or thresholds updates the vectors first.

---

## 10. Risks, limits and spikes

| Risk / limitation | Impact | Plan |
|---|---|---|
| JS bridge visible-range extraction / server-JS text-model parity | Core to EPUB tracking | **S1 spike** (doc 05 §10): 10-book corpus, all navigation/reflow cases, parity harness. Fallbacks, in order: (a) fix bridge/normalizer; (b) use **Foliate-js** in a WebView for EPUB (MIT, CFI/DOM access) with the same server model and protocol; (c) ship a clearly labelled degraded Readium-position mode only if the user accepts it — never silently. |
| Hidden text, footnotes, ruby, generated CSS content | Coverage denominator includes text never visible; 100% may be unreachable; footnotes may count only when opened | Document in UI ("coverage is of the book's text; some text may be hidden"); explicit finished; exclude non-DOM generated content by definition; test edge cases. |
| Very large single-file EPUB chapters | JS index build/query cost | Index once per resource, sample on idle, cap/measure in S1; long chapters are the corpus's stress case. |
| Scroll-mode tracking | Continuous exposure is harder to verify | Conservative cumulative exposure sampling; paginated is reference; S1 validates; scroll may be disabled for EPUB if it cannot meet invariants (settings still hide it). |
| Mask HLC semantics under clock skew | Old offline read hidden by a reset or vice versa | 24 h future rejection, HLC merge with server, flag skew; documented; tests. |
| Snapshot size for huge libraries | Setup time/memory | Compressed snapshot, measurement in M3, paginated sections as additive change if needed. |
| Annotation per-field LWW losing unrelated concurrent edits | Rare surprise | Per-field registers; losing values in history; conflict copy for delete-vs-edit. |
| Raw evidence growth | DB size | Compaction folds old ops into snapshot segments; archive retention configurable; D1 budget allows 2M intervals. |
| Two assets of the same work read on two devices | Resume may point to another format | Resume prefers the asset currently opened; show device+format label when offering a remote resume point. |
| FXL spreads / CBZ page count mismatch | Under-count or validation failure | Conservative spread handling; validate count in S3/CBZ spike; CBZ stays out of v1 if the spike fails. |

**Spike S1 is the design's load-bearing experiment.** If canonical text-offset tracking cannot be made to work with Readium and the server model, the fallback is a different EPUB view (Foliate-js), not a retreat to "furthest page reached".