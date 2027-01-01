# 13 — Screen, view and interaction catalog

**Status:** Current implementation reference (2027-01-01, M70 + Blood v0.0.30, migrations 24)
**Source of truth:** shared `redspine_client` code in `packages/client/src/` + thin Web/Android hosts. Where this catalog differs from earlier design docs, this document and the code win: [design 10](10-dark-phone-ui-system.md) and [design 11](11-visual-revamp-obsidian-crimson.md) are historical system specifications, and [design 12](12-professional-polish-plan.md) is the plan/progress record for this pass.  
**Related:** [design 09 — shared client parity](09-shared-client-parity.md), [design 12 — professional polish plan](12-professional-polish-plan.md), [design 11 — Obsidian & Crimson](11-visual-revamp-obsidian-crimson.md), [design 10 — dark phone UI](10-dark-phone-ui-system.md), [design 05 — Android app](05-android-app.md)

This catalog describes every screen, overlay, navigation path and interaction in the current shared app so UI changes have one place to check before editing. It deliberately records **what is built and verified**, not aspirational mockup features. Deliberate deferrals are listed at the end.

---

## 1. Shells, breakpoints and layout rules

The shared shell is chosen from viewport width (`v.width()`) and host platform (`s.platform == .AndroidApp`, internally `app_shell`).

| Range | Shell | Main navigation | Content / padding |
|---|---|---|---|
| `vw < 640` (phone; includes 344×882 cover screen, 360×740, 390×844) | Phone | Branded top bar (except Book Detail) + **four-tab bottom bar**: Home · Library · Explore · More | Single column; 12pt side padding below 380, otherwise 16pt; compact titles (`compact = vw < 820`, `narrow = vw < 460`) |
| `640 <= vw < 980` (foldable open / tablet, e.g. 712×840) | Fold rail | 72pt left rail: logo; Home, Library, Explore; divider; Imports, Library tools, Stats, History, Updates; spacer; More | 20pt padding; Home becomes two columns at `vw >= 680`; Library grid gains split inspector; Book Detail uses a 248pt left identity pane + right tab pane |
| `vw >= 980` (desktop Web, e.g. 1280×800, 1440×900) | Desktop Web sidebar | 240pt sidebar: brand; `Jump or search… ⌘K`; BROWSE (Home, Library, Explore); MANAGE (Imports, Library tools, Reading stats, History, Updates, Devices, Options); Libraries & shelves browse; account row + Sign out | 32pt padding; Home two columns plus Server & curation actions; Library supports Grid / List / Table; desktop Inspector on Web at `vw >= 1240` |
| Android app (`Platform.AndroidApp`) | Shared shell with app adaptations | Same responsive rules; Options includes native app options; Library split inspector applies at `vw >= 640` including wide app-shell widths | Native pairing (when unpaired) and the native EPUB/PDF reader stay Android-native; the shared chapter reader (CBZ/source manga, webtoon, LN) uses native image/zoom/letterbox bridges; shared management screens work online with host GET mirror fallback |

Additional thresholds:

- **Home two-column hub**: `vw >= 680`. Right rail is 276pt at `>= 1100`, else 224pt. Below 680, sections stack and the measured summary strip is shown.
- **Library split inspector**: grid view only, `!is_phone && vw >= 640 && (vw < 980 || app_shell)`, with at least one work. Inspector width is 240pt below 980 and 320pt at `>= 980` (app shell). It opens automatically on the first page work or the last selected work; tapping another card selects it and loads its detail.
- **Desktop Web inspector**: `vw >= 1240 && !app_shell`, opt-in via the selected work / `Inspect` / `Inspector` toggle, 320pt wide. At 980–1239 Web library stays table/grid without the persistent side inspector. (Changed from 1360 during mockup-richness restoration so 1280×800 Web shows the unfolded split view.)
- **Desktop table view**: available at `vw >= 980` on Web (not in Android app shell); exposes row inspection and bulk selection.
- **Work Detail**: phone (`< 640`) hides shell chrome for the pushed view; foldable (`640–979`) splits left identity/action pane + right tabs; desktop/tablet uses a normal centered hero with Back/Edit/Refresh topbar; About status cards become two columns at `v.width() >= 620`.
- **Auth screens**: two-panel layout (editorial hero + card) at `vw >= 920`; single-column branded card below; card max width 430pt.
- **Library batching**: 24 works per batch with sentinel-driven infinite scroll (no Previous/Next pager); the default `Recent` sort orders works by the caller's most recent reading activity first, falling back to newly updated works.

### Shared layout and styling rules

- **Radii tokens** (`theme.blood`): control 10, card 14, inner 8, floating 16, sheet 20, cover 8, badge capsule 999.
- **Type roles**: warm serif display for brand, book/work titles and editorial headings; sans for controls, body and metadata; monospace/tabular for identifiers and counts. Overlines use uppercase small labels.
- **One accent**: wine/crimson marks primary actions, active indicators and selection/wash states. Status is always icon/word + colour, never colour alone.
- **Motion**: screen enter uses a short rise/fade; overlays fade+rise; cards/rows enter with a snap; active nav/tab indicators animate via style transitions (no per-frame page rebuild). `prefer(.Reduced)` snaps geometry while keeping opacity/scroll. Work Detail tab switches do not bump `view_rev` or slide the whole page.
- **Overlays**: on phone, bottom sheet with grabber, radius 20, inset-aware; on wider screens, centered dialog (460pt for standard sheets, 520pt for palette) with scrim. Scrim click, Close/Esc, Android Back close the top overlay.
- **Touch/accessibility**: phone controls are 44pt high / at least 44×44 hit areas; fields 44pt on phone; books and interactive rows carry click labels/`aria-label` used by Web host and Android bridge.

---

## 2. Navigation, shell actions and Back order

### Phone four-tab bar

`Home`, `Library`, `Explore`, `More` only. There is deliberately **no fifth Shelves tab**. Active tab gets the crimson marker and raised/washed icon well; inactive tabs are muted. Book Detail suppresses both the top bar and bottom nav and replaces them with the pushed detail topbar and a contextual bottom action bar.

- **More** is an overlay sheet, not a route. It shows READING (Updates with unread count, History, Reading stats), LIBRARY (Request a book when acquisition is enabled, Imports, Library tools), SYSTEM (Devices, Options) and one compact `Signed in as …` account link opening Options Account (Sign out stays in Options Account/sidebar). The More tab stays active while one of those management screens is open or the sheet itself is open.
- **Phone top bar** (all screens except Book Detail, and suppressed for Library where its own scroll header carries the title): brand logo + `Redspine`, Refresh icon button, primary `+` Add a book button (opens the Library add panel). All have 44pt hit targets.

### Fold rail and desktop sidebar

- Fold rail shows only icons + labels, with section dividers; active item uses wash/border. More opens the same overlay sheet.
- Desktop sidebar groups: BROWSE (Home, Library, Explore), MEDIA (Books, Light Novels, Manga, Webtoons), MANAGE (Imports, Library tools, Devices, Options), plus expandable Libraries & shelves with counts. Library counts reflect the loaded catalog. A Web-only command-palette trigger sits under the brand; account row with Sign out is pinned at the bottom.
- The sidebar shows expansion when a library/shelf is selected; counts are real `work_count` values from facets.

### Keyboard and Back

- **`Cmd/Ctrl+K`** opens the command palette on authenticated screens (desktop sidebar also has a visible trigger; phone has no visible trigger but a hardware keyboard shortcut still works). **`Escape`** closes overlays through `Msg.CloseOverlays`.
- **Android/Web Back** calls `Model.handle_back()` in this order: reader overlays (chapters/settings/page actions/tap hint) → close chapter reader → command palette → bulk-delete confirm → request-book sheet → library manage sheet → quick-actions sheet → More sheet → revoke-device confirm → delete-book confirm → organize panel → History clear confirm → Work Detail info (personal/tracker) sheet → chapter options sheet → shelves sheet → Book actions sheet → leave active work edit → Book Detail → add panel → organize panel → Options edit mode → Options section → SourceBrowse result detail → SourceBrowse → Explore/Imports/Library tools/Stats/Devices/Options/Library/History/Updates → Home. If nothing handled it, the host may leave the app (Home Back exits).
- Forms submit on `Enter` where specified (Setup, Login, search add flows) and Back never loses in-progress scroll state during fold/unfold because routes are model state.


---

## 3. Screen catalog

### 3.1 Boot, Setup, Login (unauthenticated)

- **Boot**: centered card saying the app is connecting to the Redspine server; shows an inline error and Retry if boot fails.
- **Setup** (first run): create-library card with Username, Password (12+ character hint), optional Library name, inline error/busy state, `Create library` primary, Enter submits.
- **Login**: `Welcome back`, Username, Password, inline session/login error, `Sign in` primary, Enter submits.
- Both auth forms show the shared brand mark; at `>= 920` a split hero panel describes the library/reader features (no stock photography). All fields use the shared field style and phone 44pt height.

### 3.2 Home (Dashboard)

Purpose: reading-first personal library hub using only real model/API data.

- **Header/greeting**: serif greeting `Welcome back, <account name>` (on Android app shell, when the account name matches the device/reader label or is a generic Android label, it says `Your library`); library name as subtitle. Desktop Web gets `Jump ⌘K`; non-phone widths get Refresh in the hero row. Phone topbar carries logo/Refresh/Add.
- **Continue reading**: first section directly below the greeting (M62 removed the M61 Quick access tiles per UX feedback; there is no quick-kind strip on Home); loading/error lines; when no active progress, a calm card `No books in progress yet` with `Browse library` (and explanatory subcopy on non-compact); otherwise a list/card of real `overview_continue_entries` with real cover or gradient cloth fallback, title/authors, format/physical chip, progress meta (plus `Page N` when real), progress bar, `Resume reading` primary and outline `Details` action (`OpenWork`).
- **Collection overview**: on two-column layouts it is a right-rail card with a 2×2 grid of real counts — Books (`s.works.len()`), Reading (`ov.counts.reading`, accent when > 0), Finished, Updates (unread updates, accent when > 0) — Books/Reading/Finished navigate to Library and Updates opens Updates; shelves/libraries are the separate card below. Below 680 the compact **Collection Overview** summary strip repeats the header/chevron + Books / Reading / Finished / Updates counts.
- **Shelves & libraries card**: on two-column layouts it is a right-rail card; on phone it appears below Collection Overview when real libraries/shelves exist. `SHELVES & LIBRARIES` + `See all` → Explore; up to four real libraries/shelves with icon, name and `work_count`, opening Library/Shelf; empty copy when none.
- **Recently added**: `Recently added` heading + `View all books`; loading skeleton, errors, empty state with shelf illustration and `Add a book` / `Upload a file`, or a responsive cap of recent works (4 columns on phone; 3/4/5/6/7 as width grows) rendered with the shared carded book grid (surface + hairline border, footer format/done pill, ⋯ quick actions). Cards open Book Detail and show real format badge/progress.
- **Reading activity**: existing activity bars/readout from overview data, hidden/friendly when empty; no invented streak or review data.
- **Desktop Web only** (not Android app shell): `SERVER & CURATION` action tiles — Add a book, Upload a file, Pair a reader, View activity.
- **States**: overview/works loading text/skeletons, inline errors, empty library guidance; no fabricated counts or recommendations.
- **Important**: `Up Next` is intentionally **not present** yet (see §6).

### 3.3 Library (Catalog) + split/desktop inspector

Purpose: browse, search, filter, select and manage all catalog works.

**Phone layout** (`< 640`): only the fixed top app bar stays fixed; inside the scroll stream:

1. Compact header row: `Library` title, real `N book(s)` capsule (count-only under 368dp), `Filters` pill button with active-filter count, and icon Grid/List toggle. Filters moved out of the toolbar into this header so all secondary options are one tap away.
2. Search row only: search field + square icon Search button. The old action-chip row (Sort, Physical, Select, Request) is gone from the phone top; sort/physical/files/status/rating live in the Filters sheet, Select is a full-width sheet action (closes the sheet and enters bulk select), and Request lives in the More sheet when acquisition is enabled. Add panel toggle appears when opened.
3. Media-type strip: All / Books / Novels / Manga / Webtoons (labels can wrap/shorten).
4. Active filter chips (removable) for non-media filters; the selected media chip itself is the active state and is not duplicated in the banner.
5. Optional overview counts/Continue banner, add panel, works.

**Fold/tablet and Desktop layout**: toolbar and media strip sit above the workbench scroll; desktop keeps `Filters & shelves`, `Sort`, round `+` `Add a book`, `Request book`, `Select`/multi-select bulk bar (Web only), icon view toggle Grid/List(/Table on Web), and at `>= 1240` an inspector toggle. Files-only/Physical duplicates were dropped from the desktop toolbar (still in the filters panel). Library/shelf tab strip stays on non-phone widths only.

- **Search**: field + Search button; Enter/submit refreshes works filtered by `q`; empty search result offers Clear search and, when acquisition is on, `Request "<query>"`.
- **Filters & shelves panel/sheet**: real libraries, shelves/collections, authors, series, genres, minimum rating, physical-only and files-only; checkbox/chip selection with active count. Each library/shelf row has a `Manage` button that opens the manage sheet (open, default, pin, per-library refresh override, delete); tapping a selected chip again clears it, and phone has no top tab strip. On phone it opens as a bottom sheet with `Select` (bulk select), Clear all / `Show N books`; on desktop it expands inline under the toolbar. Active filter chips remove individual filters; Clear all resets.
- **Sort**: cycles Recent → Title → Author → Rating; compact label shortens on narrow widths.
- **Physical / E-books / Files only**: separate ownership/format filters. `Physical` filters `works` by `is_physical` in the view; `Files only` filters server query via `has_file`. Media-kind selection is a real server-side partition (`GET /api/v1/works?media_kind=book|light_novel|manga|webtoon`, with a local model guard) and selecting Manga/Webtoons/Light Novels enables series grouping.
- **View modes**: Grid (default), List, and Table on desktop Web; the toggle uses stroke icons with visible aria labels Grid/List/Table. Grid cards are 2:3 cover-first with subtle surface + hairline border, real cover or procedural cloth cover, title/author, footer metadata pill (`EPUB`, `EPUB + Physical`, `Done`) and subdued ⋯ quick actions; checked/inspected states use an accent ring + wash without reflow. List rows are compact title/author/metadata rows. Table adds Title/Author/Series/Format/Status/Rating/Copies/Added columns, ⋯ row actions, selection checkboxes, and an Inspect action at `>= 1240`.
- **Selection**: desktop bulk-select mode shows a bulk actions bar; selected works can be added/removed from libraries/shelves or deleted via a two-step confirm sheet. Selection ring is reserved only for split/desktop inspection.
- **Infinite scroll**: 24 per batch; a `catalog-sentinel` row appends the next batch when the sentinel enters the viewport/prefetch band, with a "Loading more…" range hint until the last batch and an "End of library" footer afterwards. Bulk Select all / Invert apply to the loaded works.
- **Quick actions ⋯**: opens the Book actions overlay: `Open details`, `Inspect in side pane` (Web `>= 1240` only), then libraries and shelves toggles (single full-width or 2-column grid) with checkmark when the work is inside.
- **Loading/empty/error states**: catalog skeleton cards, loading labels, inline errors, filter-aware empty state (`No matches` + Clear search/Clear filters/Request) or empty library (`No books yet` + Add/Manage guidance). Add panel contains metadata lookup (title/author/ISBN), results with cover/initials, metadata facts and Use result, plus manual fields and Save.

**Split / desktop Inspector** (`ui_catalog_inspector`):

- **When shown**: fold grid split at `640 <= vw < 980` (and Android app-shell at `>= 980`) with a selected or first-page work; desktop Web `>= 1240` when the user selects Inspect/Inspector. Not on phone; not in list/table mode. The fold split defaults to the first page work without fetching detail until selected; clicking a card selects it in place.
- **Data fetch**: selection calls `inspect_work(id)`, which enqueues `GET /works/{id}` as `Await.InspectorDetail`, cached in `Model.inspector_detail*` (separate from full `WorkDetail` state) and keyed by id; same-id selections reuse cached detail, and errors show inline. Inspectors use aligned cover slots (`slot` index = catalog visible item's mapped external cover slot, fallback 1) so no extra cover request churn is needed; before detail arrives, Physical/Digital cards fall back to Work-level flags and show `Loading copy details…`.
- **Contents**: `INSPECTOR` overline + Close (when not the automatic fold split); centered 124×186 cover (136×204 on the 320pt desktop pane) with real image or gradient cloth/spine/title/author fallback; title/subtitle/authors/series + position; star-rating/format and genre/page chips; real reading progress bar; primary action — `Continue reading` when 0 < pct < 100, `Read book` when a readable asset exists and progress is unset/finished, else `Open full details` — plus an outline `Open full details` secondary when the primary reads; `Physical copy` card (count + ownership/condition/location/lent-to line from WorkInfo, with `Loading copy details…` while fetching); `Digital copy` card with devices icon (asset line, progress %/bar, extra file count); inline detail error; `NOTES & SYNOPSIS` from WorkInfo with loading/empty state; `LIBRARIES & SHELVES` toggles with ✓ In / + Add to. All copy is real WorkInfo/progress data.
- **Layout behavior**: inspector is fixed-width beside the grid with a 1px divider; grid recalculates available width/card size; opening/selecting never resets scroll. At fold widths a clicked card selects/inspects; user opens full Work Detail with the primary button (e.g. `Open full details`).

### 3.4 Book Detail (Work Detail)

Purpose: the single authoritative work page with four tabs, redesigned hero and Physical/Digital summary within About.

- **Phone** (`< 640`): pushed topbar `← Back to library | short title | ⋯ More`; no bottom nav. The scroll contains a cover-derived gradient hero wash with centered cover (136×204, 8px frame padding, shadow), centered serif title/subtitle/authors, optional series line, centered chip row (rating, first genre, pages when present), then 4 tabs. Sticky bottom action bar (when needed on Android app shell or when edit/request active): Read/Continue on app shell, Request ebook when no readable asset and acquisition enabled, or Cancel + Save work metadata while editing; on Web phone without these actions no sticky bar is drawn.
- **Fold split** (`640–979`): left 248pt identity pane with `Back to library`, cover, title/authors, truthful reading-status badge, spacer, and Read/Continue (app shell or source next-chapter CTA), Request ebook, Book actions, Edit book, Refresh; right side contains tabs and content. Hero card is omitted in this pane layout.
- **Desktop/tablet**: topbar with Back to library, app-shell Read/Continue, Request ebook (when applicable), spacer, Edit book/Done editing (short labels on narrow) and Refresh; hero card (3pt spine strip, cover preview 144×216, serif title, subtitle, authors, chips; compact hero centers cover/info). Loading/error states inline.
- **Tabs** (fixed order, no reflow when switching): **About** (index 0), **Reading** (1), **Copies** (2), **Metadata** (3). Active tab underline/indicator animates; `Msg.WorkTab` does not bump `view_rev`. Entering Edit book switches to Metadata; leaving edit returns to About.
- **About tab**:
  - **Physical copy / Digital copy status cards** built from real `WorkInfo` editions/copies/assets using `ui_physical_copy_line` / `ui_digital_asset_line` + real reading percent: title, count, ownership/condition/location/lent-to or format/filename/state line; digital card shows % read and progress bar when 0 < pct < 100. Two columns when width >= 620, stacked otherwise.
  - **Overview actions**: on app shell with readable asset, `Continue reading`/`Read book` accent + `Manage copies` secondary; otherwise `Manage copies` is the accent primary; `Reading details` appears when progress or digital assets exist. Compact phone stacks full-width buttons. All actions switch to the appropriate tab (`Msg.WorkTab`) rather than duplicating flows.
  - **Synopsis/facts card**: real description or `No synopsis recorded yet.`; facts line joins real first published date, series + position, genres; libraries & shelves summary toggles when facets exist.
- **Reading tab**: `Reading progress & highlights`; physical-book tracking card for works with no ebook asset (Finished/Unread badge; Mark as read/unread in edit mode); per-asset friendly progress bar, reading state/rating/notes, latest reading position; annotations list (kind/chapter/quote/note, deleted marker); loading/error/empty states.
- **Copies tab**: acquisition `Request ebook` CTA when no readable asset and acquisition enabled; editions and copies with binding/page/publisher/identifier details; physical copy ownership/condition/location/lending/edit controls; digital assets with format, state, size/hash/actions; `Add physical copy` in edit mode; app-shell asset Read/Download/Share (Share after Save); inline errors/busy states.
- **Metadata tab**: read-only card explaining that metadata fields, provider suggestions and cover management open with Edit book, plus `Edit book` button; in edit mode shows `Edit book details` (title/subtitle/authors/description, Save work metadata, errors), `Import & update metadata` provider search/claims/accept/lock flows, `Cover image` panel (URL, upload, fetch from providers, remove, preview/error), and the Delete book danger zone. These panels only open during edit mode.
- **Book actions overlay** (phone topbar ⋯ / fold pane / desktop Book actions): Reading status & tags, External tracking (only when enabled in Options), Request ebook (regular works with acquisition enabled), Edit book/Done editing (regular works), Add/remove favorites, Refresh, and Delete book (media-kind-aware label; two-step confirm with consequence copy and inline error). The separate Add to shelves sheet toggles libraries/shelves from the About shelves summary and can create a shelf.
- **Shelves/library membership**: quick toggles appear in About summary and the shelves sheet; all mutate via collection actions and update facets/works.
- **Chapters panel**: chapter rows show unread dots, status/page metadata, download state and check actions; pressing and holding a row marks all chapters up to and including that one as read (already-finished chapters skipped, trailing click suppressed, with haptic and `Marked N chapters as read` notice); normal tap opens an openable chapter or toggles selection in chapter select mode; a caption notes the hold gesture.
- **External-source works** (from a source plugin): compact cover header, no About/Reading/Copies/Metadata tabs, single page with collapsible synopsis/source facts, source pill, last-checked/error line, shelves summary, lean chapter rows with icon download/read actions, Chapter options sheet, and a sticky next-chapter CTA; no Request ebook or Copies tab. Reading status & tags and optional External tracking remain in the Book actions sheet.

### 3.5 Explore

Purpose: discovery home for formats, requests, libraries/shelves, series and author/genre indexes without adding a fifth tab.

- Screen topbar (non-phone/normal shell) shows `Explore` + subtitle; phone relies on shell topbar and no longer duplicates an inner title.
- **Browse by format**: card with crimson-mark section heading and media tiles: Books (icon book), Light Novels (stack), Manga (grid), Webtoons (list). Each tile uses layered gradient/spine/icon art from the theme palette (no stock photos), title + short subtitle; tapping calls `FilterMediaKind(kind)`. Tiles are 2 across on phone and 4 across at wider widths with 86pt art. Counts are not invented.
- **Book requests** (only when `s.opt_acq_enabled`): heading, help copy, up to three recent requests from `s.acq_requests` (selected/query title, inline error if present, status badge with warning tone for queued/searching/awaiting_selection/downloading); actions `Request a book` (opens the request sheet prefilled with current query where applicable) and `View in Imports`. Hidden entirely when acquisition is off.
- **Libraries & shelves**: heading + real combined count; rows for each library (accent library icon, name, `work_count`, chevron, opens Library filter) and each shelf/collection (shelf icon, name, `work_count`, chevron, opens shelf); friendly empty copy when none. This is the canonical full shelf inventory in the four-tab model. At `vw >= 680` it sits beside Book requests in a 2-column row; on phone it stacks below requests.
- **Series** (when facets exist): crimson-mark heading and 1/2/3-column mini cards (phone/fold/desktop) with a real matching cover thumb when available or gradient series icon, name, and real `N book(s)` count; tapping a series calls `OpenSeriesInLibrary` → clears other search/filters/sort/grouping state and opens Library filtered by `series` with the matching works loaded. No invented "x of y" progress bars.
- **Authors & Genres** (when facets exist): labeled 2-column grids of buttons `Name (count)`; tapping calls `OpenAuthorInLibrary` / `OpenGenreInLibrary` → clears other search/filters/sort/grouping state and opens Library filtered by `author` / `genre` with matching works loaded. Limit is 8 each; full inventories remain available in Library filters/sidebar facets.
- **Browse sources** (when any source plugin is installed): card with active-source count, `Manage` → Options Sources & Plugins, optional kind filter chips (All/Manga/Light Novels/Webtoons) and source sort, plus up to 3 source rows by default (`All sources (N)` expands all) with kind/language meta; tapping a row opens Popular and `Latest` opens the latest feed.

### 3.5.1 SourceBrowse and source series detail

Reached from Explore source rows or Options → Sources & Plugins → Browse. `SourceBrowse` is a full pushed screen (phone topbar Back/Refresh, same on wider layouts) with `Popular` / `Latest` / `Search` tabs; optional declarative `Filters` panel (Genre/Status/Order chips from the descriptor, Clear/Apply/Done, active summary) and result order cycling Default/Title/Author. Search mode adds a query field + Search button; loading shows `Contacting source…` with Cancel, errors show inline Retry, and a responsive 2/3/4/5-column cover grid uses the 54-slot cover window, sentinel infinite scroll (`Loading more…` / `Keep scrolling for more` / `End of feed` or `End of search results` for paginated search results), and eager next-page prefetch. Search pagination appends pages with duplicate-id protection and resumes after returning from a chapter/reader. Selecting a cover pushes the source series detail: cover, title/author, source pill, `Add to library` / `In library` state, collapsible `About` synopsis, and chapters with Oldest/Newest order toggle, loading/error/Retry/empty states, and chapter rows that open the shared reader preview. Source filters live in an inline panel, not a modal overlay.

### 3.6 Imports (upload + acquisition review)

Reached from More sheet, fold rail, desktop MANAGE, palette, and related CTAs.

- **Upload a book file** panel: `Upload file` (native Android document picker/chunked upload progress + Cancel; Web file input), format note EPUB/PDF, Auto-approve toggle (`Auto-approve: on/off`), progress phase/percent bar when uploading, inline upload error, help copy.
- **Staged imports** list: rows show title/summary, format/state badge (Needs review, Analyzing, Approved, Rejected, Duplicate, Failed with warning/danger tone), error text, analysis job state/progress/error, linked-to-catalog note, and View import / View; empty state with Upload file CTA.
- **Import review** panel (after selecting): metadata title/authors/file format/size/language/publisher/ISBN/analysis job; for `needs_review`, inline metadata edit fields (title, authors, language, publisher) with Save import, then approval box: `Approve as new work` (primary), approve into existing catalog work list, Reject import / reject reason and error/busy states. Approved/rejected/duplicate states show status and appropriate actions.
- **Book requests (acquisition) panel**: always present on Imports, linking to Options when acquisition is off; when enabled it provides the query/author request form, Refresh, and request cards with status badge, selected result/file/staged import note, inline error, actions Cancel request, Retry request, Open staged import, and result-selection buttons when `awaiting_selection`; refresh/list loading and empty states. Files dropped into the server's watched `REDSPINE_INBOX_DIR` appear here as staged imports (handled files move to `.processed/` / rejected files to `.rejected/`). The Request a book sheet is an overlay (see §4).

### 3.7 Library tools (Jobs, Duplicate Center, Genres & tags)

Reached from More / fold rail / desktop MANAGE / palette / dashboard links. Header tabs `Jobs | Duplicates | Genres & tags` show one focused panel at a time:

- **Background jobs**: heading + help line, `Run queued jobs` accent button (or running label) and `Refresh jobs`; job cards show kind label, state badge (queued/running/waiting_retry/failed/canceled/completed etc., warning/danger where appropriate), attempts `n/max` plus progress for running, cancel-requested flag, target/error/updated time line; Cancel job for queued/waiting_retry/running, Retry job for failed/canceled; busy labels; loading/error/empty states (`No activity yet` → View library).
- **Duplicate Center**: `Refresh duplicates` action, help copy, inline loading/error/notice/empty state, and groups by `Same ISBN` or `Same title and author`; the first work is marked `Keep` and each other work has `Merge into kept` (busy label while merging), moving editions/copies/assets/chapters/shelves/reading state to the kept work.
- **Genres & tags**: `Refresh`, create fields for New genre/tag (`Create genre` / `Create tag`), list rows with work counts, `Set target` / `Target` badge, `Merge into target`, and empty-only Delete; inline error/notice/busy states.

### 3.8 Devices (Pair a reader + sync)

Reached from More / fold rail / desktop MANAGE / palette.

- **Pair a reader** panel: explanation, `Create pairing code` primary (busy/error), result card with large mono pairing code, server URL when available, instructions, expiry clock + single-use note.
- **Reading sync log** panel: summary of sync position/active ops/archived range, loading/error, `Compact sync log` action with busy label; help copy explains new snapshot behavior for stale cursors.
- **Paired devices** panel: device cards with name/platform/revoked state, paired/last-seen/revoked times, `Revoke device` danger-ghost action opening two-step revoke confirm sheet (with inline error/busy); empty state with Create pairing code CTA.
- On Android, initial pairing remains the native pairing screen when unpaired; this shared screen is available after session establishment and for management.

### 3.9 Options

Reached from More / fold rail / desktop MANAGE / palette.

Options is a searchable hub (`options-search` with matching-section results) grouped into **READING & LIBRARY** (Reader & library, Downloads & storage, Privacy & security), **SOURCES & SYNC** (Sources & Plugins, Metadata & Requests, Updates & Notifications, External tracking) and **APP & SYSTEM** (Account, server & updates; Backup, export & diagnostics; Accessibility & language). Rows show short descriptions plus live summary badges (theme/mode, downloads/cache, lock state, sources/updates, IRC, refresh schedule, tracker, version, backup, language/font scale). Selecting a row pushes its subpage using a top-bar back arrow + section title (no duplicated in-body Options header); phone layouts stack rows/actions.

- **Account, server & updates** (`general`): Android app options/update panel on app shell (update status/check, download & install, app version) and `Server version` badge/line.
- **Reader & library**: two cards — Reading appearance (theme Obsidian/Sepia/Paper/OLED/Warm, typeface, default chapter reading mode vertical/RTL/LTR/spread, double-tap zoom, Wi-Fi-only ahead prefetch) and Text layout (font size, line spacing, margins, reset defaults); notes say changes apply live to manga/LN/native readers and per-work overrides stay on each book.
- **Downloads & storage**: download/cache summary, numbered download rows and clear/delete actions; server status and platform storage path sit behind a `Technical details` expander.
- **Privacy & security**: incognito reading, Android FLAG_SECURE secure screen, PIN app lock + lock delay/device credential fallback, and privacy explainers.
- **Sources & Plugins**: opt-in built-in template quick-add rows (available 8 built-ins), custom JSON descriptor install (disabled by default until toggled), per-source enabled switch, update badge/Update, allowed-host list, Browse, Remove, kind/language/sort filtering, Refresh chapters, busy/error states; see §3.5.1 for browsing.
- **Metadata & Requests**: IRC acquisition status/source copy (environment/options/off) with edit toggle and server/channel/credentials/TLS verify/timeout fields, validation/save/busy states, plus metadata provider cards (Open Library, Google Books, Hardcover, Amazon, Goodreads) with capability/status badges, edit-mode enable toggles and optional API keys, and an `Add a book from metadata` action.
- **Updates & Notifications**: separate Scheduled refresh and Notifications & upcoming cards; refresh enable/interval with human interval hint (e.g. `Current: every 6 h`), smart skip, Skip completed/on hold/dropped (default on; excludes inactive personal statuses from scheduled/bulk refreshes; explicit Sync chapters stays available), Wi-Fi-only refresh, new-chapter/download-finish/error toggles, quiet hours, estimated upcoming releases, save/busy/error/notice states.
- **Backup, export & diagnostics**: `Export JSON` / `Export progress CSV` with busy/notice/error and Android share action; server backup status (DB/blob sizes/notes) with CLI commands and restore guidance behind `Advanced: CLI tools`; expandable redacted diagnostics report with Android Copy/Share actions.
- **External tracking**: AniList enable toggle (`Show external tracking on book pages`, persisted opt-in; legacy connected accounts auto-enable), concise configured/connect status, sync actions, and server env-var setup notes behind `Connection help`; tracker entry UI lives in the Work Detail Book actions sheet.
- **Accessibility & language**: locale (English/Spanish/Arabic/system), system font scale toggle, haptics, reduced motion, incognito and accessibility notes.
- **Metadata & Requests edit mode** and other editable subpages persist via Save; Back exits an Options subpage before leaving Options.

### 3.10 Android native surfaces (Pairing and EPUB/PDF Reader)

The shared client is the Android main shell, but pairing when unpaired and the native EPUB/PDF reading canvas remain native Blood screens in `packages/android` (the shared chapter reader in §3.13 is shared canvas UI with native image/zoom bridges):

- **Pairing**: shown when the device is unpaired or auth is lost (instead of shared Boot/Login/Setup). Vector emblem + `Redspine Reader`, tagline `Your library, wherever you read`, `CONNECT A SERVER`; fields Server URL, 8-character Pair code, Device name (default `Android Reader`); `Pair device` primary; inline pairing errors; short pairing steps and app version footer. On success the app enters the shared shell.
- **Reader**: native EPUB/PDF immersive canvas, launched from shared `Read`/`Continue` actions (`Msg.ReadWork`), shown as a pushed view with `Opening book…` loading and friendly error + Back to Library fallback. Center tap toggles the floating HUD.
  - **EPUB HUD**: Back to Library, title/authors, `Marks N` toggle, `Aa` display sheet; progress text + 11-segment scrubber (10% jump steps); quick A-/pt/A+/Aa controls; tools `Contents / Search / Highlight / Bookmark` (2×2 grid below 380pt, single row otherwise); `Prev / Next` only in Pages mode. Display sheet: five reading themes, Serif/Sans/Mono, font size/line spacing/margin/paragraph-gap steppers, Scroll/Pages flow, and 1/2 columns when `vw >= 640 && !continuous`. Two-column spread uses a center hinge gutter (44pt).
  - **PDF HUD**: Back, title, Dim/Bright toggle, progress + scrubber, tools `Contents / Search / Options`, zoom `- / % / +` and pan controls above 100%, `Prev / Next`. Display sheet: Dim on/off, zoom controls, Reset zoom.
  - **Sheets**: shared overlay scrim + display/TOC/search/marks sheets; TOC jumps to entries; search finds with prev/next hit and jump; marks lists bookmarks/highlights with jump/delete; scrim/center tap or Back dismisses. **Highlight mode** shows selection controls, optional note, Save highlight/Cancel. Embedded EPUB/LN images are tappable and open a full-screen 50–400% zoom/pan illustration lightbox (Back/Escape closes; pinch/double-tap-drag bridge; on-demand 1024 px hi-res decode).
  - **Native Back order**: highlight mode → display sheet → marks sheet → search sheet → TOC → HUD chrome → shared shell (refresh overview on return). In the shared shell the same physical Back key calls `Model.handle_back` as listed in §2.

### 3.11 History and Updates

Both are top-level shared screens reachable from More, fold rail, desktop MANAGE, command palette and Home/sidebar entries; phone keeps them under More rather than adding tabs.

- **History**: `History` panel with Refresh, `Clear` (confirm overlay), search query + Search, loading/error/notice states, and an empty state (`No reading history yet` → Browse library). Entries are grouped by day label with work title, chapter label or `Whole book`, page progress, timestamp, media-kind badge, and `Continue`/`Open` plus `Remove` actions; `Load older history` appears when a cursor exists.
- **Updates**: `Chapter updates` panel with `Refresh sources`, `Mark all read`, Unread/Downloaded filters, media-kind chips (All/Book/LN/Manga/Webtoon), source filter chips, loading/error/notice states, entry rows with work/chapter/source/date and downloaded badge, read/open actions, `Load more updates`; unread count feeds sidebar/More/palette/Home badges. Empty state offers Refresh sources.

### 3.12 Reading stats

A dedicated shared `Stats` screen (`Reading statistics`) reached from sidebar/fold rail/More/palette. It loads `GET /api/v1/reading/stats` (device reading sessions and daily activity synced to the server) with Refresh stats, loading/error states, summary cards for **Time read**, **Current streak** and **Sessions**, a totals line (units read, books reading/finished, annotations), monthly reading bars and recent daily rows; empty state when no sessions exist.

### 3.13 Shared chapter reader (manga, webtoon, light novel)

`ui_reader.blood` renders CBZ/manga/webtoon chapters and online source chapters on the shared canvas (online LN text uses the same reflowable text mode, `max_w: 680`). It handles per-chapter local progress restore/debounce/flush and offline outbox writes, on-demand next-chapter loading near the end with a labelled boundary/transition card, and end-card actions (`Mark finished & Next chapter` / `Mark finished & Back`, `Previous chapter`). Unread chapters always start at page 1, and buffered progress saves stay bound to their original source/series/chapter context so switching items cannot carry a page number across series. Offline chapters read local `file://` pages; online pages go through the cached source image proxy/Android `AndroidImgQ` fetch/decode queue with tall-strip tiling and zoom/pan.

- **Modes/input**: mode toggle cycles `Vertical` / `RTL paged` / `LTR paged` / `2-page spread`; paged mode supports swipe/drag snap, edge resistance, tap zones, keyboard/volume keys, RTL/LTR order, spread pairing only on wide/landscape/foldable viewports and logical-page preservation across rotation/mode changes. Text chapters reject paged/spread modes.
- **HUD**: center tap toggles chrome. Topbar: `Back to book`, chapter label (plus `Incognito · progress not saved` when active), mode toggle, zoom percent/reset (phone) or −/%/+ controls (wider). Bottombar: Prev/Next chapter, page counter + scrubbable progress bar, mobile-data prefetch notice, and `Chapters` / `Page actions` / `Settings` buttons. A compact live progress pill appears when HUD is hidden.
- **Overlays**: `Chapters` sheet (current marker, bookmarks/status, jump), `Reader settings` (theme, mode, brightness, tap zones, volume-key invert, auto-scroll for text, keep awake, incognito, progress indicator), `Page actions` (download page image, share saved page, bookmark chapter, download/remove chapter, inline error/notice), and one-time tap hint.

---

## 4. Overlays and sheets

All use the shared overlay/sheet framework: scrim blocks input, sheet/dialog slides/fades in, Close button (44pt) and scrim click close; phone bottom sheet vs desktop centered sheet. Overlays are mutually exclusive top layers; notice rail hides while another overlay is open.

| Overlay | Open triggers | Contents / actions | Close / Back |
|---|---|---|---|
| **More sheet** | Phone More tab; fold rail More | READING: Updates (with unread count), History, Reading stats; LIBRARY: Request a book (if enabled), Imports, Library tools; SYSTEM: Devices, Options; footer account link opening Options Account | Close button, scrim, Back |
| **Command palette** | `Cmd/Ctrl+K` (authenticated shell) or desktop sidebar trigger; mobile shows bottom-style sheet, desktop top-anchored dialog | Query field; real matching BOOKS (opens work detail); GO TO & ACTIONS: Home/Library/Explore, Add a book, Imports/Library tools/Devices/Reading stats/History/Updates/Options; desktop-only Grid/Table switch; Esc/Close | Esc key, Close, scrim, Back |
| **Book actions (Library)** | Card ⋯ / quick actions | Open details; library toggles; shelf toggles; New shelf name + Create; empty copy if none | Close/scrim/Back |
| **Filters sheet (phone)** | Phone Filters button; active filter button | Scrollable Libraries/Shelves/Authors/Series/Genres/Rating/Physical/Files only controls; Clear all; Show N books | Show closes; Close/scrim/Back; Back clears via close action |
| **Request a book** | Request CTA in Explore/Library/Book Detail/More/empty search (acq enabled) | Search query, optional author, Request book, Refresh; recent requests with states/progress/errors and result download buttons; Open Imports | Close/scrim/Back |
| **Book actions (Book Detail)** | Phone topbar ⋯ / fold pane / desktop Book actions | Reading status & tags; External tracking (only when enabled); Request ebook (regular works with acquisition enabled); Edit book / Done editing (regular works); Add/remove favorites; Refresh; Delete book/novel/manga/webtoon (opens two-step delete confirm) | Close/scrim/Back |
| **Reading status & tags sheet** | Book actions → Reading status & tags | Personal status/rating/notes/tags panel with save/error states | Close/scrim/Back |
| **External tracking sheet** | Book actions → External tracking (when enabled) | AniList search/link, status/progress/score/dates/private, save/unlink, settings shortcut | Close/scrim/Back |
| **Chapter options sheet** | Chapters panel → options button | Search; filter All/Unread/Read/Reading/Downloaded/Bookmarked; sort Oldest/Newest/Chapters ↓↑/Published ↓↑/Title; select chapters, download unread, reset filters; per-work refresh override seconds + Save; Done | Close/scrim/Back |
| **Add to shelves** | Libraries & shelves summary/controls in Book Detail About | Library/shelf toggles, create shelf field | Close/scrim/Back |
| **Delete book confirm** | Book Detail delete | Consequence copy, Cancel delete / Confirm delete, inline error | Cancel/scrim/Back |
| **Bulk delete confirm** | Library bulk bar delete | Count/consequence copy, Cancel/Confirm | Cancel/scrim/Back |
| **Revoke device confirm** | Device Revoke | Device name consequence copy, Cancel/Confirm revoke, inline error | Cancel/scrim/Back |
| **History clear confirm** | History → Clear | Consequence copy (progress not deleted), Keep history / Clear history, inline error | Cancel/scrim/Back |
| **Reader Chapters / Settings / Page actions / Tap hint** | Reader HUD buttons or first open | See §3.13: chapter jump, reader prefs, page download/share/bookmark/chapter download, one-time tap hint | Close/scrim/Back |
| **Notice rail** | Transient operation results / queue | Coloured status icon, message, `+N more`, timed progress line, Undo action for reversible actions, dismiss ×; sits above bottom nav on phone and offset from sidebar width | Timed auto-dismiss, Undo/dismiss, not a blocking overlay |

Sheet error/loading/busy states stay inline inside the sheet; destructive confirmations use danger styling and explicit consequence wording. Behind an open overlay, global Escape/Back closes the overlay first.

---

## 5. Shared states, controls and content rules

- **Badges**: shared `ui_badge` maps states to ready/success, warning (queued, searching, awaiting_selection, downloading, needs_review, awaiting_analysis, duplicate, waiting_retry) and danger; pill capsule with word label, never colour alone. Formats show EPUB/PDF/CBZ or `—`.
- **Buttons**: primary accent (wine void text), secondary soft surface, ghost/icon, danger solid/danger-ghost for destructive actions; fixed heights 44pt phone/38–40 desktop; labels centre with cap trim; busy labels replace action text while disabling repeats.
- **Fields and toggles**: token field style with focus ring; labels above fields on narrow layouts, grid columns on wide; Enter submits auth/search/request flows; selection chips/toggles indicate on-state with wash + accent border + check/word.
- **Cards and grids**: pages/cards use flat surface tiers, radii tokens and hairline borders only where needed; shared book cards compute responsive column counts from available width (no fixed pixel card widths that clip at fold); cover images use external slots with procedural gradient/cloth monogram fallback when no cover exists.
- **Loading**: skeleton grid cards for catalog, inline `Loading…` labels for panels/sheets, busy states on buttons; layout size stays stable.
- **Empty states**: shared `ui_empty_state` uses a vector icon, title, guidance and a single clear CTA (Browse library, Add a book, Upload file, Clear filters, Create pairing code, View library).
- **Errors**: inline error paragraphs in danger tone at the control/panel where they occur; session expiry clears session and returns to Login with the message; failed fetch/refresh keeps existing data visible.
- **Notices/Undo**: notice queue with limited concurrent items, `+N more`, timer line, real Undo messages for reversible library/collection/delete-adjacent actions where supported, dismiss ×; success/task/problem icon+colour.
- **Cover handling**: shared `ui_cover_preview` and card covers use real cover URLs when present, otherwise dark cloth gradient + spine + serif title/initial. Cover slots are intentional/reused; unknown covers never look broken.
- **No fabricated data**: counts shown come from works/facets/overview/WorkInfo/progress; absent fields are omitted or shown as explicit empty labels, never as zero-looking fake stats.

---

## 6. Deliberate deferrals and current limits

These are product decisions from the mockup review, not accidental omissions. Previously listed items that have since shipped — watched inbox/share-target intake, Duplicate Center/work merge, genre/tag admin, Reading stats, offline chapter downloads, paged reader modes, SourceBrowse/source settings, share targets, PIN/FLAG_SECURE — are implemented and covered in §3–4. Remaining deferrals as of 2027-01-01:

1. **Four phone tabs, no fifth `Shelves` tab.** Shelves/libraries live canonically in Explore (full list with counts), Library filters/sidebar facets, and quick toggles in sheets/inspector/BookDetail.
2. **`Up Next` is deferred** until real chapter/series progress data exists in the model/API. It is not rendered with placeholder/guessed entries.
3. **No streak, review counts or rating totals on Home** unless real data is returned; the Reading stats screen shows real synced session/streak data; no fake collection counts, no invented mockup numbers.
4. **No stock photography** in format tiles or auth/editorial art; vector icons/theme gradient art and real covers only.
5. **Book Detail keeps its four tabs** (`About / Reading / Copies / Metadata`) for local/library works; external-source works use a single compact page (§3.4). The mockup's single long page is not adopted. The Library inspector is a compact summary, not a duplicate detail page.
6. **Media-kind filtering is a server-side catalog partition.** `GET /api/v1/works` accepts `media_kind` (validated to `book`/`light_novel`/`manga`/`webtoon`), the client sends the active media-kind filter and also guards locally, and selecting Manga/Webtoons/Light Novels enables series grouping.
7. **Typography/formatting identity remains** warm serif for brand/titles/editorial and sans for controls/body/metadata; no wholesale all-sans rewrite.
8. **Offline/native boundary**: shared management screens require a live authenticated session (with host GET mirror fallback for works/overview/collections/libraries when offline); Android pairing and the native EPUB/PDF reader remain platform-native, while the shared chapter reader/offline chapter downloads use shared canvas UI plus native image/download/zoom bridges and reading-progress outbox.
9. **Legacy/mockup extras not built**: notification bell/avatar menu, full standalone series/chapter detail screens (beyond the Work Detail Chapters panel and source series detail), drag-and-drop anywhere on Web, and a review/ratings UI.
10. **Original product items not yet built in this slice:** camera/ISBN barcode scanner + offline scan queue, a full local bsqlite catalog mirror/offline management browsing, PDF rotation/pinch zoom and PDF highlights/notes, CBR and fixed-layout EPUB readers, and optional auto-download-ahead/remove-after-read chapter preferences. See designs 01/05/06/08 and [DEVELOPMENT](../DEVELOPMENT.md) for their planned status.

---

## 7. Platform differences (Web vs Android app shell)

| Area | Web host | Android app shell |
|---|---|---|
| Navigation | Desktop sidebar includes command palette trigger and table/selection workbench; same shared mobile/fold shell at narrow widths | Same shared shell responsive rules; native reader/pairing take over where applicable; Options includes app settings panel |
| Library | Grid/List/Table at desktop; inspector at >=1240 Web; split inspector in fold widths | Grid/List; split inspector at >=640 including wide app-shell; table/bulk mode are Web-only |
| Book Detail | Read/Continue/Book actions/Manage copies/Reading details (Web has no native EPUB/PDF handoff, so Read/Download flows differ) | Sticky bottom action bar with Read/Continue native handoff; shared chapter reader for CBZ/source chapters; asset Read/Download/Share through Android bridges; edit bar Cancel/Save |
| Uploads/covers | Web file input, chunked upload progress | Native document/cover picker, chunked upload progress/Cancel, MediaStore Downloads save, share chooser |
| Pairing | Shared Devices screen pairing code/URL | Native pairing when unpaired, then shared Devices screen |
| Options | Shared Options hub (server/account, reader, storage, privacy, sources/plugins, metadata/requests, updates, backup/export/diagnostics, tracking, accessibility) | Adds shared native-backed app options/update panel |
| Back | Browser/back navigation uses model back handler | System Back handled by Android host + JNI fallback; Home Back exits |

---

## 8. Design-token and component quick reference

- **Tokens live in** `packages/client/src/theme.blood`: Obsidian & Crimson dark palette, radii above, control sizes, typography helpers, font faces, semantic colour helpers (ink, surfaces, accent, danger/success/warning, hairline lines).
- **Shared helpers in** `packages/client/src/ui.blood`: `ui_card_style`, `ui_panel_style`, `ui_inner_style`, `ui_field_style`, `ui_primary_style`, `ui_secondary_style`, `ui_danger_style`, `ui_overlay_sheet`, `ui_badge`, `ui_work_tabs`, `ui_book_card`, `ui_books_grid`, `ui_catalog_inspector`, `ui_dashboard_*`, `ui_explore_*`, `ui_more_sheet`, `ui_command_palette`, `ui_notice_rail`, `ui_empty_state`.
- **Model state in** `packages/client/src/model.blood`: routes/screen enum, `Await` request kinds including `WorkDetail` and `InspectorDetail`, `inspector_work_id`/`inspector_open`/`inspector_detail*`, catalog filters/view modes/selection, work detail/reading state, imports/acquisition/devices/jobs/options, notices and Back handler.
- **Hosts**: `packages/web` wraps the wasm client in the browser surface and host JS fallback/polish; `packages/android` embeds the same client surface with native host bridges and reader/pairing activities.

---

## 9. Verification pointers

- Root check: `$HOME/.blood/bin/blood check`.
- Shared client model tests: `cd packages/client && $HOME/.blood/bin/blood test src/model_tests.blood src/model_jobs_tests.blood --engine native` (also supports `--engine vm`).
- Server tests: `blood test packages/server` (current 94/94) and full offline gate `PASS=26 FAIL=0`.
- Android core tests: `BLOOD_BIN=$HOME/.blood/bin/blood bash packages/android/run-tests.sh`.
- Web wasm: `cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm`.
- Visual phone/fold/desktop evidence: `python3 packages/web/scripts/web_phone_shots.py` (outputs `packages/web/evidence/phone-*.png` and `web-phone-shots.txt`).
- Real-server smoke: `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 python3 packages/web/scripts/web_real_smoke.py` (outputs `phone-real-*.png`, `real-*.png`, `web-real-smoke.txt`).
- Full gate (when Android SDK/JDK env is configured): `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`; Android UX runtime suite lives under `packages/android/scripts/`.

When changing a screen, update this catalog (sections 3–6) alongside the code and evidence. Earlier design docs 10/11 remain the rationale/token history; design 12 tracks the polish plan and its implementation notes.


