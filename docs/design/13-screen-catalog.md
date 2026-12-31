# 13 — Screen, view and interaction catalog

**Status:** Current implementation reference (2026-12-30, M62 Home cleanup + Explore links + simplified Library)  
**Source of truth:** shared `redspine_client` code in `packages/client/src/` + thin Web/Android hosts. Where this catalog differs from earlier design docs, this document and the code win: [design 10](10-dark-phone-ui-system.md) and [design 11](11-visual-revamp-obsidian-crimson.md) are historical system specifications, and [design 12](12-professional-polish-plan.md) is the plan/progress record for this pass.  
**Related:** [design 09 — shared client parity](09-shared-client-parity.md), [design 12 — professional polish plan](12-professional-polish-plan.md), [design 11 — Obsidian & Crimson](11-visual-revamp-obsidian-crimson.md), [design 10 — dark phone UI](10-dark-phone-ui-system.md), [design 05 — Android app](05-android-app.md)

This catalog describes every screen, overlay, navigation path and interaction in the current shared app so UI changes have one place to check before editing. It deliberately records **what is built and verified**, not aspirational mockup features. Deliberate deferrals are listed at the end.

---

## 1. Shells, breakpoints and layout rules

The shared shell is chosen from viewport width (`v.width()`) and host platform (`s.platform == .AndroidApp`, internally `app_shell`).

| Range | Shell | Main navigation | Content / padding |
|---|---|---|---|
| `vw < 640` (phone; includes 344×882 cover screen, 360×740, 390×844) | Phone | Branded top bar (except Book Detail) + **four-tab bottom bar**: Home · Library · Explore · More | Single column; 12pt side padding below 380, otherwise 16pt; compact titles (`compact = vw < 820`, `narrow = vw < 460`) |
| `640 <= vw < 980` (foldable open / tablet, e.g. 712×840) | Fold rail | 72pt left rail: logo; Home, Library, Explore; divider; Imports, Activity; spacer; More | 20pt padding; Home becomes two columns at `vw >= 680`; Library grid gains split inspector; Book Detail uses a 248pt left identity pane + right tab pane |
| `vw >= 980` (desktop Web, e.g. 1280×800, 1440×900) | Desktop Web sidebar | 240pt sidebar: brand; `Jump or search… ⌘K`; BROWSE (Home, Library, Explore); MEDIA (Books, Light Novels, Manga, Webtoons); MANAGE (Imports, Activity, Devices, Options); Libraries & shelves browse; account row + Sign out | 32pt padding; Home two columns plus Server & curation actions; Library supports Grid / List / Table; desktop Inspector on Web at `vw >= 1240` |
| Android app (`Platform.AndroidApp`) | Shared shell with app adaptations | Same responsive rules; Options includes native app options; Library split inspector applies at `vw >= 640` including wide app-shell widths | Native pairing (when unpaired) and the EPUB/PDF reader stay Android-native; shared shell management is online-only |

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

- **More** is an overlay sheet, not a route. It shows the signed-in account name/role and: Request a book (only when acquisition is enabled), Imports, Activity, Devices, Options, Sign out (labeled Unpair device on Android app shell). The More tab stays active while one of those management screens is open or the sheet itself is open.
- **Phone top bar** (all screens except Book Detail, and suppressed for Library where its own scroll header carries the title): brand logo + `Redspine`, Refresh icon button, primary `+` Add a book button (opens the Library add panel). All have 44pt hit targets.

### Fold rail and desktop sidebar

- Fold rail shows only icons + labels, with section dividers; active item uses wash/border. More opens the same overlay sheet.
- Desktop sidebar groups: BROWSE (Home, Library, Explore), MEDIA (Books, Light Novels, Manga, Webtoons), MANAGE (Imports, Activity, Devices, Options), plus expandable Libraries & shelves with counts. Library counts reflect the loaded catalog. A Web-only command-palette trigger sits under the brand; account row with Sign out is pinned at the bottom.
- The sidebar shows expansion when a library/shelf is selected; counts are real `work_count` values from facets.

### Keyboard and Back

- **`Cmd/Ctrl+K`** opens the command palette on authenticated screens (desktop sidebar also has a visible trigger; phone has no visible trigger but a hardware keyboard shortcut still works). **`Escape`** closes overlays through `Msg.CloseOverlays`.
- **Android/Web Back** calls `Model.handle_back()` in this order: command palette → bulk-delete confirm → request-book sheet → quick-actions sheet → More sheet → revoke-device confirm → delete-book confirm → filter/organize sheet → Book Detail work-shelves sheet → Book Detail actions sheet → leave active work edit → Book Detail → Library → add panel → organize panel → Options edit mode → Explore/Imports/Activity/Devices/Options/Library → Home. If nothing handled it, the host may leave the app (Home Back exits).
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
- **Collection overview**: on two-column layouts it is a right-rail card with a 2×2 grid of real counts — Books (`s.works.len()`), Reading (`ov.counts.reading`, accent when > 0), Finished, Shelves (`facets.collections.len()`) — tiles navigate to Library/Explore; Shelves is the total shelf count, not a fifth tab. Below 680 the compact **Collection Overview** summary strip repeats the header/chevron + Books / Reading / Finished / Shelves counts.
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
- **Physical / E-books / Files only**: separate ownership/format filters. `Physical` filters `works` by `is_physical` in the view; `Files only` filters server query via `has_file`. (Media-type selection currently sets the media-kind filter/grouping state; it does not partition returned works by media kind yet.)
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
- **Fold split** (`640–979`): left 248pt identity pane with `Back to library`, cover, title/authors, truthful reading-status badge, spacer, and app-shell Read/Continue, Request ebook, Edit book, Refresh; right side contains tabs and content. Hero card is omitted in this pane layout.
- **Desktop/tablet**: topbar with Back to library, app-shell Read/Continue, Request ebook (when applicable), spacer, Edit book/Done editing (short labels on narrow) and Refresh; hero card (3pt spine strip, cover preview 144×216, serif title, subtitle, authors, chips; compact hero centers cover/info). Loading/error states inline.
- **Tabs** (fixed order, no reflow when switching): **About** (index 0), **Reading** (1), **Copies** (2), **Metadata** (3). Active tab underline/indicator animates; `Msg.WorkTab` does not bump `view_rev`. Entering Edit book switches to Metadata; leaving edit returns to About.
- **About tab**:
  - **Physical copy / Digital copy status cards** built from real `WorkInfo` editions/copies/assets using `ui_physical_copy_line` / `ui_digital_asset_line` + real reading percent: title, count, ownership/condition/location/lent-to or format/filename/state line; digital card shows % read and progress bar when 0 < pct < 100. Two columns when width >= 620, stacked otherwise.
  - **Overview actions**: on app shell with readable asset, `Continue reading`/`Read book` accent + `Manage copies` secondary; otherwise `Manage copies` is the accent primary; `Reading details` appears when progress or digital assets exist. Compact phone stacks full-width buttons. All actions switch to the appropriate tab (`Msg.WorkTab`) rather than duplicating flows.
  - **Synopsis/facts card**: real description or `No synopsis recorded yet.`; facts line joins real first published date, series + position, genres; libraries & shelves summary toggles when facets exist.
- **Reading tab**: `Reading progress & highlights`; physical-book tracking card for works with no ebook asset (Finished/Unread badge; Mark as read/unread in edit mode); per-asset friendly progress bar, reading state/rating/notes, latest reading position; annotations list (kind/chapter/quote/note, deleted marker); loading/error/empty states.
- **Copies tab**: acquisition `Request ebook` CTA when no readable asset and acquisition enabled; editions and copies with binding/page/publisher/identifier details; physical copy ownership/condition/location/lending/edit controls; digital assets with format, state, size/hash/actions; `Add physical copy` in edit mode; app-shell asset Read/Download/Share (Share after Save); inline errors/busy states.
- **Metadata tab**: read-only card explaining that metadata fields, provider suggestions and cover management open with Edit book, plus `Edit book` button; in edit mode shows `Edit book details` (title/subtitle/authors/description, Save work metadata, errors), `Import & update metadata` provider search/claims/accept/lock flows, `Cover image` panel (URL, upload, fetch from providers, remove, preview/error), and the Delete book danger zone. These panels only open during edit mode.
- **More/actions overlay** (phone topbar ⋯): Request ebook when enabled, Edit book/Done editing, Refresh, Delete book; delete uses a two-step confirm sheet with consequence copy and inline error. The separate Work shelves sheet toggles libraries/shelves from the About shelves summary.
- **Shelves/library membership**: quick toggles appear in About summary and the shelves sheet; all mutate via collection actions and update facets/works.

### 3.5 Explore

Purpose: discovery home for formats, requests, libraries/shelves, series and author/genre indexes without adding a fifth tab.

- Screen topbar (non-phone/normal shell) shows `Explore` + subtitle; phone relies on shell topbar and no longer duplicates an inner title.
- **Browse by format**: card with crimson-mark section heading and media tiles: Books (icon book), Light Novels (stack), Manga (grid), Webtoons (list). Each tile uses layered gradient/spine/icon art from the theme palette (no stock photos), title + short subtitle; tapping calls `FilterMediaKind(kind)`. Tiles are 2 across on phone and 4 across at wider widths with 86pt art. Counts are not invented.
- **Book requests** (only when `s.opt_acq_enabled`): heading, help copy, up to three recent requests from `s.acq_requests` (selected/query title, inline error if present, status badge with warning tone for queued/searching/awaiting_selection/downloading); actions `Request a book` (opens the request sheet prefilled with current query where applicable) and `View in Imports`. Hidden entirely when acquisition is off.
- **Libraries & shelves**: heading + real combined count; rows for each library (accent library icon, name, `work_count`, chevron, opens Library filter) and each shelf/collection (shelf icon, name, `work_count`, chevron, opens shelf); friendly empty copy when none. This is the canonical full shelf inventory in the four-tab model. At `vw >= 680` it sits beside Book requests in a 2-column row; on phone it stacks below requests.
- **Series** (when facets exist): crimson-mark heading and 1/2/3-column mini cards (phone/fold/desktop) with a real matching cover thumb when available or gradient series icon, name, and real `N book(s)` count; tapping a series calls `OpenSeriesInLibrary` → clears other search/filters/sort/grouping state and opens Library filtered by `series` with the matching works loaded. No invented "x of y" progress bars.
- **Authors & Genres** (when facets exist): labeled 2-column grids of buttons `Name (count)`; tapping calls `OpenAuthorInLibrary` / `OpenGenreInLibrary` → clears other search/filters/sort/grouping state and opens Library filtered by `author` / `genre` with matching works loaded. Limit is 8 each; full inventories remain available in Library filters/sidebar facets.

### 3.6 Imports (upload + acquisition review)

Reached from More sheet, fold rail, desktop MANAGE, palette, and related CTAs.

- **Upload a book file** panel: `Upload file` (native Android document picker/chunked upload progress + Cancel; Web file input), format note EPUB/PDF, Auto-approve toggle (`Auto-approve: on/off`), progress phase/percent bar when uploading, inline upload error, help copy.
- **Staged imports** list: rows show title/summary, format/state badge (Needs review, Analyzing, Approved, Rejected, Duplicate, Failed with warning/danger tone), error text, analysis job state/progress/error, linked-to-catalog note, and View import / View; empty state with Upload file CTA.
- **Import review** panel (after selecting): metadata title/authors/file format/size/language/publisher/ISBN/analysis job; for `needs_review`, inline metadata edit fields (title, authors, language, publisher) with Save import, then approval box: `Approve as new work` (primary), approve into existing catalog work list, Reject import / reject reason and error/busy states. Approved/rejected/duplicate states show status and appropriate actions.
- **Book requests (acquisition) panel**: always present on Imports, linking to Options when acquisition is off; when enabled it provides the query/author request form, Refresh, and request cards with status badge, selected result/file/staged import note, inline error, actions Cancel request, Retry request, Open staged import, and result-selection buttons when `awaiting_selection`; refresh/list loading and empty states. The Request a book sheet is an overlay (see §4).

### 3.7 Activity (Jobs)

Reached from More / fold rail / desktop MANAGE / palette / dashboard links.

- Heading `Background jobs` + help line; `Run queued jobs` accent button (or running label) and `Refresh jobs`.
- Job cards: kind label, state badge (queued/running/waiting_retry/failed/canceled/completed etc., warning/danger where appropriate), attempts `n/max` plus progress for running, cancel-requested flag, target/error/updated time line; Cancel job for queued/waiting_retry/running, Retry job for failed/canceled; busy labels.
- Loading/error/empty states (`No activity yet` → View library).

### 3.8 Devices (Pair a reader + sync)

Reached from More / fold rail / desktop MANAGE / palette.

- **Pair a reader** panel: explanation, `Create pairing code` primary (busy/error), result card with large mono pairing code, server URL when available, instructions, expiry clock + single-use note.
- **Reading sync log** panel: summary of sync position/active ops/archived range, loading/error, `Compact sync log` action with busy label; help copy explains new snapshot behavior for stale cursors.
- **Paired devices** panel: device cards with name/platform/revoked state, paired/last-seen/revoked times, `Revoke device` danger-ghost action opening two-step revoke confirm sheet (with inline error/busy); empty state with Create pairing code CTA.
- On Android, initial pairing remains the native pairing screen when unpaired; this shared screen is available after session establishment and for management.

### 3.9 Options

Reached from More / fold rail / desktop MANAGE / palette.

- **Android app options panel** (app shell only): shared native-backed app options/settings (reader/app preferences, update status/check and download/install status from `ui_app_options_panel`) rendered above server panels.
- **Server version panel**: `Server version` with `Running Redspine server <version>` line and update hint.
- **Book requests (IRC acquisition) panel**: status/source copy (environment/options/off), edit toggle (`Edit settings`/`Done`), server/credentials fields and TLS verify/timeout controls in edit mode, Save/Cancel, inline validation/errors/busy; non-edit mode shows summary and enabled/disabled state. Request action here launches sheet separately.
- **Metadata providers panel**: fixture/built-in provider, Google Books, Hardcover, Amazon, Goodreads cards with enable/disable toggles and capability notes; narrow layout stacks provider toggles to their own row; save/busy/error states.
- **Account** section: signed-in user/role and Sign out (also in More sheet/sidebar).
- **Settings edit mode**: entering Edit opens editable fields and persists via save; Back exits edit mode before leaving Options.

### 3.10 Android native surfaces (Pairing and Reader)

The shared client is the Android main shell, but pairing when unpaired and the reading canvas remain native Blood screens in `packages/android`:

- **Pairing**: shown when the device is unpaired or auth is lost (instead of shared Boot/Login/Setup). Vector emblem + `Redspine Reader`, tagline `Your library, wherever you read`, `CONNECT A SERVER`; fields Server URL, 8-character Pair code, Device name (default `Android Reader`); `Pair device` primary; inline pairing errors; short pairing steps and app version footer. On success the app enters the shared shell.
- **Reader**: native EPUB/PDF immersive canvas, launched from shared `Read`/`Continue` actions (`Msg.ReadWork`), shown as a pushed view with `Opening book…` loading and friendly error + Back to Library fallback. Center tap toggles the floating HUD.
  - **EPUB HUD**: Back to Library, title/authors, `Marks N` toggle, `Aa` display sheet; progress text + 11-segment scrubber (10% jump steps); quick A-/pt/A+/Aa controls; tools `Contents / Search / Highlight / Bookmark` (2×2 grid below 380pt, single row otherwise); `Prev / Next` only in Pages mode. Display sheet: five reading themes, Serif/Sans/Mono, font size/line spacing/margin/paragraph-gap steppers, Scroll/Pages flow, and 1/2 columns when `vw >= 640 && !continuous`. Two-column spread uses a center hinge gutter (44pt).
  - **PDF HUD**: Back, title, Dim/Bright toggle, progress + scrubber, tools `Contents / Search / Options`, zoom `- / % / +` and pan controls above 100%, `Prev / Next`. Display sheet: Dim on/off, zoom controls, Reset zoom.
  - **Sheets**: shared overlay scrim + display/TOC/search/marks sheets; TOC jumps to entries; search finds with prev/next hit and jump; marks lists bookmarks/highlights with jump/delete; scrim/center tap or Back dismisses. **Highlight mode** shows selection controls, optional note, Save highlight/Cancel.
  - **Native Back order**: highlight mode → display sheet → marks sheet → search sheet → TOC → HUD chrome → shared shell (refresh overview on return). In the shared shell the same physical Back key calls `Model.handle_back` as listed in §2.

---

## 4. Overlays and sheets

All use the shared overlay/sheet framework: scrim blocks input, sheet/dialog slides/fades in, Close button (44pt) and scrim click close; phone bottom sheet vs desktop centered sheet. Overlays are mutually exclusive top layers; notice rail hides while another overlay is open.

| Overlay | Open triggers | Contents / actions | Close / Back |
|---|---|---|---|
| **More sheet** | Phone More tab; fold rail More | Account card; Request a book (if enabled); Imports; Activity; Devices; Options; Sign out (Unpair device on Android app shell) | Close button, scrim, Back |
| **Command palette** | `Cmd/Ctrl+K` (authenticated shell) or desktop sidebar trigger; mobile shows bottom-style sheet, desktop top-anchored dialog | Query field; real matching BOOKS (opens work detail); GO TO & ACTIONS: Go to Home/Library/Explore, Add a book, Go to Imports/Activity/Devices/Options; desktop-only Grid/Table switch; Esc/Close | Esc key, Close, scrim, Back |
| **Book actions (Library)** | Card ⋯ / quick actions | Open details; Inspect in side pane (Web >=1240); library toggles; shelf toggles; empty copy if none | Close/scrim/Back |
| **Filters sheet (phone)** | Phone Filters button; active filter button | Scrollable Libraries/Shelves/Authors/Series/Genres/Rating/Physical/Files only controls; Clear all; Show N books | Show closes; Close/scrim/Back; Back clears via close action |
| **Request a book** | Request CTA in Explore/Library/Book Detail/More/empty search (acq enabled) | Search query, optional author, Request book, Refresh; recent requests with states/progress/errors and result download buttons; Open Imports | Close/scrim/Back |
| **Work actions (Book Detail)** | Phone topbar ⋯ | Request ebook (when enabled), Edit book / Done editing, Refresh, Delete book (opens two-step delete confirm) | Close/scrim/Back |
| **Work shelves** | Libraries & shelves summary/controls in Book Detail About | Library/shelf toggles for the work | Close/scrim/Back |
| **Delete book confirm** | Book Detail delete | Consequence copy, Cancel delete / Confirm delete, inline error | Cancel/scrim/Back |
| **Bulk delete confirm** | Library bulk bar delete | Count/consequence copy, Cancel/Confirm | Cancel/scrim/Back |
| **Revoke device confirm** | Device Revoke | Device name consequence copy, Cancel/Confirm revoke, inline error | Cancel/scrim/Back |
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

These are product decisions from the mockup review, not accidental omissions:

1. **Four phone tabs, no fifth `Shelves` tab.** Shelves/libraries live canonically in Explore (full list with counts), Library filters/sidebar facets, and quick toggles in sheets/inspector/BookDetail.
2. **`Up Next` is deferred** until real chapter/series progress data exists in the model/API. It is not rendered with placeholder/guessed entries.
3. **No streak, review counts or rating totals** unless real data is returned; no fake collection counts, no invented mockup numbers.
4. **No stock photography** in format tiles or auth/editorial art; vector icons/theme gradient art and real covers only.
5. **Book Detail keeps its four tabs** (`About / Reading / Copies / Metadata`); the mockup's single long page is not adopted. The Library inspector is a compact summary, not a duplicate detail page.
6. **Media-kind filtering is not yet a server-side catalog partition.** Media kinds are modeled/filter state (Books/Light Novels/Manga/Webtoons) and selecting Manga/Webtoons/Light Novels enables series grouping; returned works are still the all-works catalog query rather than separately partitioned kinds.
7. **Typography/formatting identity remains** warm serif for brand/titles/editorial and sans for controls/body/metadata; no wholesale all-sans rewrite.
8. **Offline/native boundary**: shared management screens require a live authenticated session; native Android pairing, reader and reading-progress outbox remain platform-native. Shared shell Android media actions go through the host bridge.
9. **Legacy/mockup extras not built**: notification bell/avatar menu, full series/chapter detail screens, drag-and-drop anywhere on Web, and a review/ratings UI.
10. **Original product items not yet built in this slice:** camera/ISBN barcode scanner + offline scan queue, a full local bsqlite catalog mirror/offline management browsing, watched server inbox/share-intent intake, Duplicate Center/work merge, normalized genre-tree/tag admin, a dedicated Stats/sessions screen, PDF rotation/pinch zoom and PDF highlights/notes, and multi-format CBZ/CBR/Manga/Webtoon readers. See designs 01/05/06/08 and [DEVELOPMENT](../DEVELOPMENT.md) for their planned status.

---

## 7. Platform differences (Web vs Android app shell)

| Area | Web host | Android app shell |
|---|---|---|
| Navigation | Desktop sidebar includes command palette trigger and table/selection workbench; same shared mobile/fold shell at narrow widths | Same shared shell responsive rules; native reader/pairing take over where applicable; Options includes app settings panel |
| Library | Grid/List/Table at desktop; inspector at >=1240 Web; split inspector in fold widths | Grid/List; split inspector at >=640 including wide app-shell; table/bulk mode are Web-only |
| Book Detail | Read/Continue/Manage copies/Reading details (Web has no native reader handoff, so Read/Download flows differ) | Sticky bottom action bar with Read/Continue native handoff; asset Read/Download/Share through Android bridges; edit bar Cancel/Save |
| Uploads/covers | Web file input, chunked upload progress | Native document/cover picker, chunked upload progress/Cancel, MediaStore Downloads save, share chooser |
| Pairing | Shared Devices screen pairing code/URL | Native pairing when unpaired, then shared Devices screen |
| Options | Shared server/IRC/metadata options | Adds shared native-backed app options panel |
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
- Shared client model tests: `cd packages/client && blood test src/model_tests.blood --engine vm`.
- Server tests: `blood test packages/server`.
- Android core tests: `BLOOD_BIN=$HOME/.blood/bin/blood bash packages/android/run-tests.sh`.
- Web wasm: `cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm`.
- Visual phone/fold/desktop evidence: `python3 packages/web/scripts/web_phone_shots.py` (outputs `packages/web/evidence/phone-*.png` and `web-phone-shots.txt`).
- Real-server smoke: `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 python3 packages/web/scripts/web_real_smoke.py` (outputs `phone-real-*.png`, `real-*.png`, `web-real-smoke.txt`).
- Full gate (when Android SDK/JDK env is configured): `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh`; Android UX runtime suite lives under `packages/android/scripts/`.

When changing a screen, update this catalog (sections 3–6) alongside the code and evidence. Earlier design docs 10/11 remain the rationale/token history; design 12 tracks the polish plan and its implementation notes.


