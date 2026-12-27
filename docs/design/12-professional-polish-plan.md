# 12 — Professional polish plan from foldable & mobile mockups

**Status:** Implemented and verified (2026-12-27; shared client + Web/Android evidence; remaining deferrals listed below and in [design 13](13-screen-catalog.md))  
**Inputs reviewed:** four mockups from another agent — Unfolded Home Hub, Unfolded Library Split View, Unfolded Explore & Requests, Mobile 4-screen sheet (Home / Library / Explore & Request / Book Details).  
**Baseline:** current shared `redspine_client` UI (Obsidian & Crimson, fold rail, phone 4-tab shell, Library grid/list/table, Explore format/requests/collections, Work Detail tabs, motion pass `753b7ef`/`f2f88a7`).


### Implementation status (2026-12-27)

The polish slice is implemented in `packages/client/src/{ui,model,theme}.blood` and documented as the current view/interaction contract in [design 13 — screen, view and interaction catalog](13-screen-catalog.md):

- **Decisions locked:** keep **four** phone tabs (no fifth `Shelves` tab); keep the warm serif + sans identity; keep Work Detail's four tabs; keep shelves canonical in Explore (plus Library filters/sidebar/inspector/sheets); **defer `Up Next`** until real chapter/series progress exists; omit streaks/reviews/fake counts and stock photos.
- **Layout thresholds:** Home becomes two-column at `vw >= 680`; Library split inspector opens for grid view at `640 <= vw < 980` (and Android app shell wider widths) with a 240/320pt pane; Web desktop inspector opens at `>= 1240`; phone stays single-column 4-tab shell. This resolves the plan's proposed 760pt split to the user's foldable phone width (712×840 evidence) and restores the unfolded Library split on 1280×800 Web.
- **Tokens/polish:** radii bumped to `CONTROL=10, CARD=14, INNER=8, FLOATING=16, SHEET=20, COVER=8`; badge warning tone maps queued/searching/awaiting_selection/downloading/needs_review/awaiting_analysis/duplicate/waiting_retry; selection/inspection rings and subdued card ellipsis; flat toolbar.
- **Home:** Continue Reading card with real cover/fallback cover, format/physical chip, page line when real, Resume + Details actions, empty state; quick `All books / Physical / E-books` chips with icons and real counts (→ Library with filters reset); Collection Overview card with header/chevron on phone and real Shelves card when libraries/shelves exist; Recently Added grid with carded covers, metadata pills, ⋯ actions; activity, loading/empty/error states; app-shell greeting uses `Your library` when the user label is a device/generic reader name.
- **Library + inspector:** phone scroll header/toolbar/media/overview inside the scroll stream; icon view toggle (Grid/List/Table), icon search submit and round crimson `+` add on fold/desktop; grid cards use subtle surface + hairline borders, metadata pill `EPUB + Physical`, and footer ⋯; split/fold and desktop inspector load real detail through `Await.InspectorDetail` (`GET /works/{id}`) into `inspector_detail*` without touching WorkDetail state; cover slots align with page grid slots; larger 124/136pt cover with title/author fallback; star rating, format, genre and page chips; series position; Notes & Synopsis plus loading/empty states; Physical/Digital cards use real `WorkInfo` counts/lines and devices icon; primary acts as Continue/Read/Open full details with outline `Open full details` secondary when readable; shelves toggles inline.
- **Explore:** crimson section headings; vector-art format tiles with layered spines/icon badge (no stock photos) in 2 columns on phone and 4 across at wider widths; 2-column Libraries & shelves + Book Requests at `vw >= 680`; recent request queue with status badges/errors and request/import actions when acquisition is on; Series cards with cover thumbs/icon + real book counts in 1/2/3-column grids; Authors/Genres grids; single title (duplicate mobile Explore header removed).
- **Book Detail:** centered compact hero on a cover-derived gradient wash with larger 136×204 cover, series line, real rating/genre/page chips; About Physical/Digital status cards (Digital uses devices icon and real page position) + primary + outline secondary actions, synopsis/facts card, shelves summary; removed contradictory `At a Glance` block on compact/fold overview; tabs preserved and tab-switch no longer bumps `view_rev`.
- **Android reader resume fix:** continuous-scroll page turns emitted `reason:"scroll"`, which the sync server rejected and dropped from the outbox, leaving resume at the initial offset 0. Android now emits `page_turn`; the server still accepts legacy `scroll` as an alias; pending outbox ops sync before opening a book; multi-asset works prefer the overview resume asset.
- **Deferred / known limits:** `Up Next` and streaks/reviews; media-kind tiles select the existing media-kind filter/series grouping and do not yet partition the server catalog by media kind; no fifth tab; full multi-format readers remain the separate Phase 5 track. Verification evidence is recorded in [DEVELOPMENT](../DEVELOPMENT.md) and [design 13 §9](13-screen-catalog.md#9-verification-pointers).

---

## 1. Overall assessment

The mockups raise Redspine from "clean dark admin app" to "consumer reading app" in four ways worth copying:

1. **Reading-first Home.** Continue Reading is the hero with cover, progress, format/location facts and one clear Resume CTA; collection stats and discovery sit around it instead of above it.
2. **Foldable-native composition.** Unfolded Home uses a main column plus a right rail (Overview, Shelves, Up Next); unfolded Library uses a cover grid plus a persistent work inspector. Phone is a deliberate compact subset, not a squeezed desktop.
3. **Distinct physical vs digital identity.** Book Details and the Library inspector separate Physical Copy and Digital Copy state with their own facts and actions. That is Redspine's differentiator and should lead the design.
4. **Specific, stateful UI.** Real counts, progress bars, format/location chips, queue status pills (Ready/Queued), Data-derived badges and clear empty/disabled handling make the screens feel alive.

The mockups are strongest as **composition and hierarchy references**. They are weaker as literal specs: several numbers/states are invented, the format taxonomy mixes unrelated dimensions, and a full Book Detail page is duplicated inside the Library inspector.

---

## 2. Good things to adopt

| Area | What works | Where to apply |
|---|---|---|
| Home hierarchy | Continue Reading hero; compact Collection Overview; Recently Added covers; Up Next rail | Phone Home and unfolded/tablet Dashboard |
| Foldable layout | Labeled icon rail; main content + right rail on unfolded Home; grid + inspector on unfolded Library | ≥760pt content width, rail at ~64–76pt |
| Library search/filter | Search field, media-type chips with counts, inline sort, active filter state, clean summary counts | Replace the boxed toolbar on phone/fold and widen on desktop |
| Book cards | Cover-first 2:3 cards with clear title/author and format/ownership/progress metadata | `ui_book_card`, Inspector, Recently Added |
| Book Details | Centered cover/identity; Physical Copy and Digital Copy cards; Resume Reading primary CTA; Update Physical Progress secondary; shelf chips; synopsis/notes | Rework Work Detail Overview/hero; keep existing tabs underneath |
| Explore | Format tiles, Shelves & Libraries list with counts, Book Requests with recent queue and actions | Improve current Explore panels instead of leaving them as plain buttons |
| Status language | Green Ready, amber Queued, crimson accent; icon + word; tabular counts | Shared badges, request/import rows, stats |
| Cover/surface style | Rounded panels, subtle hairlines, restrained crimson | Keep tokens; tune radii/elevation/spacing rather than copying stock photos |

---

## 3. What I would do differently (guardrails)

1. **Keep taxonomy orthogonal.** The mockup mixes "Physical Books / E-Books" (ownership/format) with "Light Novels / Manga & Webtoons" (media kind). Keep **media type** (Books, Light Novels, Manga, Webtoons) as the primary filter, and **Physical / E-books / Files only** as separate format/ownership filters. Explore tiles map to media types; physical/ebook shortcuts stay in Library filters and Home chips.
2. **No fabricated data.** Do not add the mockup's `14-day streak`, `4.8 (1,240 reviews)`, review counts, or mock `146 / 62 / 24 / 32` numbers unless the server provides them. Use real counts from Library/facets/overview/copies. A streak should only exist if the sync log can compute it honestly.
3. **No stock photography in format tiles.** Photo tiles (bookstore shelf, e-reader, manga stacks) would fight the Obsidian & Crimson identity and the real cover art. Use real cover mosaics from the user's library, or restrained vector/typographic tiles derived from format icons and palette. If a library has no covers yet, show the existing typographic fallback elegantly.
4. **Do not duplicate shelves everywhere.** The mockups show shelves in the Explore sidebar panel, a Shelves bottom tab, Library filters, and the rail. Pick one canonical surface:
   - **Recommended:** add a fifth `Shelves` tab with a real Shelves & Libraries screen (counts, open filter, create shelf, recent shelves); Explore stops listing the full shelf inventory and only shows discovery (formats, requests, active series, maybe a compact "Your shelves" row with See all).
   - If the Shelves tab is not worth the extra navigation, keep 4 tabs and make Explore's Libraries & shelves section the canonical list.
5. **Do not replace our tabbed Book Detail with a single giant page.** Keep `About / Reading / Copies / Metadata` (feature depth matters). Redesign the hero + About content to match the mockup's identity/status/CTA hierarchy. Avoid the duplicate "AT A GLANCE: Unread" vs "In progress 43%" contradiction by having one status model.
6. **Keep our serif/sans identity; don't go all-sans.** Adopt the mockup's clear sans hierarchy for controls, metadata, tables and dense utility headers, but keep our warm serif for brand, book titles, editorial empty states and Home hero. Normalize type scale/weights instead of letting every section title compete.
7. **Border and radius discipline.** The mockup puts a rounded card around nearly every block. Keep our tinted-surface elevation, use 10–14pt radius for main cards, hairlines only for inputs/selected chips/floating sheets/overlays, and avoid the mockup's strong red glow around covers/details. One subtle cover shadow/tint is enough.
8. **Split view has to fit the fold.** A rail + 2-column grid + 300pt inspector is fine on wide unfolded/tablet widths but crushes a 712pt fold (the current 712×840 evidence). Plan compact variants: split inspector at content width ≥ ~760pt with a tighter 2-col grid; below that, tapping a card opens an inspector sheet or the Work Detail page. Never squeeze cover titles to one letter.
9. **Do not copy mockup chrome that implies missing features.** No notification bell or avatar menu unless there is real functionality; keep topbar actions contextual (Refresh where useful, Add, search, More). Primary "Add" belongs to Library and Home; Work Detail uses Back + More.
10. **Up Next only when real.** Derive Up Next from actual data (series order / reading state `want_to_read` / unfinished edition) or defer. Don't invent a hardcoded queue.
11. **Keep the current compact phone Library lesson.** With its fixed app bar + scrollable title/toolbar, phone Library must not go back to stacked static chrome. Put media chips and summary in the scroll stream; keep search/filter row compact.

---

## 4. Current gaps to close (surface by surface)

| Surface | Current | Target |
|---|---|---|
| Phone shell | 4-tab bottom bar (Home/Library/Explore/More); topbar brand + refresh + add; serif H1 greeting | Decide 5th Shelves tab; cleaner phone header (brand + title/search/actions); no device-name greeting; consistent 44pt targets |
| Home | Continue reading empty box, summary strip, Recently Added, activity; desktop Server/Curation strip | Continue Reading hero card with real cover/progress/Resume; overview with real counts/shelves; Up Next when data exists; unfolded 2-column layout; remove device greeting |
| Library | Boxed toolbar (search, Filters & shelves, Files only/Physical, Sort, Grid/List); media chips; 2-col large covers; circled ... under titles; foldable rail + 2-col grid only | Cleaner floating search/filter row; media chips + counts; Physical/E-book separate; refined card metadata/progress/overflow; skeleton grid; foldable split inspector; preserve desktop table workbench |
| Explore | Browse-by-format buttons; Book Requests only when acq enabled; Libraries & shelves rows; empty when no shelves | Media tiles with real cover/vector art + counts; Requests with recent queue/status/Retry; Shelves preview or move to Shelves tab; Active Series if supported |
| Book Detail | Hero card with cover + title/author, 4 tabs; About tab shows shelves + At a glance; primary read action in topbar/sticky area | Hero identity with cover/shadow, title, author, series, rating/genre/page chips; Physical and Digital status cards; Resume/Read primary + Update physical secondary; synopsis/notes; shelves chips; keep tabs, no duplicate status |
| Components | Several one-off button/card patterns; badges vary by screen; typography roles inconsistent | Tokenized Card/Panel/Badge/Chip/MetaRow/StatBlock/ProgressBar/BookCard(Cover/Row); consistent spacing scale; skeleton/empty/error variants |

---

## 5. Phased improvement plan

### Phase 0 — Foundations, data audit, tokens (1–2 days)

- Audit mockup metrics against the model/API:
  - real counts: total works, reading/finished/unread, physical/ebook counts, shelves/libraries and their `work_count`, per-media-kind counts (Books/Light Novels/Manga/Webtoons), series counts/progress if available;
  - overview entries: title/author/progress + formats/copies/shelf location if available;
  - request queue: acquisition list state/last 2–3 items + retry/open actions;
  - Work Detail: physical copies (edition/ownership/shelf/condition), asset/progress, shelves, notes/synopsis, rating/pages/genres.
- Add server/client fields only where missing (e.g. media/format count aggregates, active series progress if we want Active Series); derive count stats in one place, never in UI loops per row.
- Define token/component contract: spacing scale (4/8/12/16/20/24), radii (8 control, 12 card, 16 sheet, 6 cover), surface tiers, status badge styles (`Ready`, `Queued`, `Failed`, `Needs review`), title/body/meta sizes, focus ring, 44pt targets.
- Update design 10/11 where they conflict (tab count, typography roles).

**Acceptance:** data dictionary checked against API/model tests; no mockup literal fake counts; token contrast checks pass; component names and scope agreed before screen edits.

### Phase 1 — Shell, navigation, shared components (2–3 days)

- Phone shell: settle 4 vs 5 tabs; implement approved bar with active mark/transition, safe-area and Android Back; compact header variants; remove oversized "Welcome back" header.
- Fold/unfold rail: labeled rail, correct selected state, content width breakpoints (`compact`, `rail`, `split`, `desktop`); no coverage of content by rail/insets.
- Shared components: BookCard (grid/row), StatusBadge, CountChip, ProgressBar, StatTile, SectionHeader, InspectorCard, EmptyState, SkeletonCard, IconButton, ActionRow.
- Motion: content crossfade/rise only where it doesn't move the whole page; no tab jump; respects reduced motion.

**Acceptance:** routes/navigation and Back smoke tests pass; screenshots at 344×882, 360×740, 390×844, 712×840, 840×900, 1280×800, 1440×900; no horizontal clipping; 44pt targets; no layout shift on state change.

### Phase 2 — Home Hub (phone + unfolded) (2–3 days)

- Continue Reading hero: cover, title/author, progress bar + percent/page, format/location chips, Resume Reading CTA; empty state keeps a calm Browse library action.
- Collection Overview: real Book/Reading/Finished/Shelves counts with navigation; no fake streak; format shortcut chips mapped to real filters.
- Recently Added: improved BookCards; visible metadata/progress; overflow menu subdued.
- Unfolded layout: two-column main + right rail (Overview, Shelves preview if 4-tab, Up Next only with real derivation); phone stacks naturally.
- Loading/empty/offline states and skeleton cards.

**Acceptance:** populated and empty Home screenshots; CTA opens reader for a work with asset; counts match API fixtures; no fabricated fields; 712/840 layouts reviewed; scroll and skeleton smooth.

### Phase 3 — Library polish + foldable split inspector (3–4 days)

- Replace boxed toolbar: search + Filters (active count) + Sort; media chips row with counts; Physical/E-book/Files only inside Filters; active filter row only when filtering; keep phone title/search scroll behavior.
- Refine cards: cover 2:3, title/author, format/ownership mini badges, reading progress bar overlay, consistent trailing width, selection ring reserved (no reflow); cover fallback art upgrade.
- Foldable split view: select a card → right inspector (cover, title/author/series, rating/genre/pages, physical copy summary, digital progress, Resume/Read, Add/Edit copy, shelves, synopsis). At <760pt use inspector sheet/work detail; keep desktop table/inspector and bulk selection.
- Cache detail fetch per selected work; preserve scroll/selection across view changes; skeleton inspector.

**Acceptance:** grid/list/table work on phone/fold/desktop; split inspector opens fixture data and actions work; selection/scroll never jumps; 30+ book fixture renders; tests updated.

### Phase 4 — Explore, Shelves, Requests, Series (3–4 days)

- Media tiles (Books/Light Novels/Manga/Webtoons) with real counts and cover-mosaic/vector art; tap opens filtered Library.
- Book Requests panel: real queue preview (2–3 recent) with status badges, Retry/Open/Refresh in Imports, Options config link; hidden/disabled clearly when acquisition is off.
- Shelves & Libraries: if 5th tab approved, build canonical Shelves screen (lists, counts, open filter, create shelf, empty state); otherwise keep compact preview on Explore and link to Library filter.
- Active Series cards only if series data/progress is reliable; otherwise show Authors/Series facets already in facets without inventing progress.
- Loading/error/empty states; no stock imagery.

**Acceptance:** acquisition enabled/disabled/failed/ready fixtures match; creating/opening a shelf works from its canonical surface; no duplicate shelf lists without clear purpose; phone and unfolded screenshots reviewed.

### Phase 5 — Book Details / Work Detail redesign (3–4 days)

- Hero identity block: centered/refined cover with restrained shadow/tint, title, author, series/edition, rating/genre/pages chips (only real fields); single reading-status treatment.
- Physical Copy card and Digital Copy card:
  - physical: edition/ownership/shelf/condition, Add/Edit copy;
  - digital: format/asset, progress bar/percent/pages, Resume/Read primary, download/share on Android;
  - graceful states for no copies/no digital asset.
- Shelves chips + manage; synopsis/description expandable; notes; keep existing About/Reading/Copies/Metadata tabs and Metadata provenance/Copies/lending flows.
- Foldable wide: allow a 2-column detail header (identity left, status/actions right) without duplicating Library inspector; phone keeps sticky action bar; tab switches never slide the whole page.
- No duplicate contradictory status labels; loading skeleton for detail fetching.

**Acceptance:** fixtures for physical-only, digital-only, both, none, long title/synopsis; Resume/Read opens correct flow; Add/Edit copy roundtrip; tab switches stable; screenshots and smoke tests updated.

### Phase 6 — Accessibility, performance, evidence, release polish (2–3 days)

- A11y: labels/roles for new controls, focus order, 44pt touch, focus ring, contrast, status not conveyed by color alone, reduced-motion captures.
- Responsive matrix: 344×882, 360×740, 390×844, 712×840, 840×900, 1024×768, 1280×800, 1440×900; folded/unfolded rail; large text sanity.
- Performance: no per-frame rebuilds for selection/hover; cover payload/caching; skeleton instead of blocking spinners; tab/sheet transitions stay frame-friendly; inspect Android emulator for crash/insets/Back.
- Evidence: update `web_phone_shots.py`, `web_real_smoke.py`, Android emulator checks, docs 10/11/12 and `docs/DEVELOPMENT.md`; regenerate artifacts/APK.

**Acceptance:** full offline verification gate passes; screenshot set reviewed; no regressions in reader/native flows; docs and release artifacts updated.

---

## 6. Decisions to confirm before coding

1. **Fifth `Shelves` tab?** Recommended: yes, only if we build a real Shelves & Libraries screen and remove the full duplicate list from Explore. Otherwise keep 4 tabs.
2. **Typography:** Recommended: keep warm serif for brand/book titles/editorial moments; use sans-semibold for screen headers, dense section labels, stats and controls.
3. **Fold split threshold:** Recommended: persistent Library inspector at content width ≥ 760pt; below that open the inspector as a sheet/work detail.
4. **Up Next / streak:** Recommended: omit streak unless computed from sync history; add Up Next only after a real rule/data source exists.
5. **Book Detail structure:** Recommended: keep 4 tabs and rebuild hero + About; do not collapse all tabs into one page.

## 7. Sequencing if time is limited (first polish slice)

1. Phase 3 Library toolbar + cards + foldable inspector.
2. Phase 2 Home Continue Reading hero + real overview.
3. Phase 5 Book Detail hero + Physical/Digital cards + CTAs.
4. Phase 4 Explore tiles + request queue.
5. Phase 1 shell/5th-tab decision last (touches every screen), then Phase 6 evidence/QA.
