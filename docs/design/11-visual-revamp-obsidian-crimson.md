# 11 — Visual & UX revamp: Obsidian & Crimson, multi-format, foldable and Web-vs-mobile parity

**Status:** Phases 1–4 implemented & verified (2026-12-27); Phase 5 multi-format readers are advanced by designs 14–15 (CBZ ingest, online manga/webtoon + LN text readers, seamless next-chapter scroll, offline chapter downloads via job 4206, paged RTL/LTR + 2-page spread mode, EPUB/LN illustration lightbox; CBR/fixed-layout EPUB remain open)
**Supersedes / evolves:** [design 10 — Dark and phone UI system](10-dark-phone-ui-system.md) (keeps dark-only tokens, shared icons, notice/Undo rail and sheet foundations while fixing layout defects, retiring `Manage`/`Done` mode, introducing the Obsidian & Crimson visual system, adding Manga/Webtoon/Light Novel IA, foldable-aware layouts and Web-workbench vs phone-companion differentiation)  
**Related:** [01 — Product definition](01-product.md), [02 — Domain model](02-domain-model.md), [04 — Reading, progress and sync](04-reading-sync.md), [05 — Android app](05-android-app.md), [09 — Shared Web/Android client parity](09-shared-client-parity.md), [10 — Dark and phone UI system](10-dark-phone-ui-system.md), [research 10 — Scrolling, foldable layout and reader virtualization](../research/10-scrolling-and-reader-patterns.md), [research 12 — Blood UI design survey](../research/12-blood-ui-design-survey-2026-12-25.md), [research 14 — Blood UI patterns](../research/14-blood-ui-patterns-2026-12-26.md)


**Current implementation note (2026-12-27 professional polish pass; deltas superseded by later work where noted):** this document remains the Obsidian & Crimson rationale and token history. Where its target specs differ from the built UI, [design 13 — screen, view and interaction catalog](13-screen-catalog.md) is the current source of truth. Key deltas at the time of this pass: phone has four tabs (Home/Library/Explore/More, no Shelves tab); Home is reading-first with no `Up Next` until real series/chapter progress exists and no streak/reviews; on Android app shell the greeting falls back to `Your library` when the account label is a device/generic reader name; Library split inspector is active on fold widths `640–979` (grid view) plus wide Android app-shell, while Web keeps its collapsible right inspector (thresholds later tuned in design 12/13; current `>=1240` per design 13); Work Detail keeps four tabs (`About / Reading / Copies / Metadata`) with Physical/Digital status cards in About and no separate Series Detail page yet; Explore uses four vector-art media tiles + recent request queue + Libraries & shelves/Series/Authors/Genres rows; media-kind selection drives filter state/series grouping and is also a server-side catalog filter in the current API; radii tokens are control 10 / card 14 / inner 8 / floating 16 / sheet 20 / cover 8; and full multi-format CBZ/CBR/Manga/Webtoon readers were still Phase 5 at the time of this pass (CBZ/Manga/Webtoon/light-novel readers, offline downloads, paged modes and the illustration lightbox have since shipped in designs 14–15; CBR/fixed-layout EPUB remain open).

---

## 1. Purpose, product stance and core principles

Design 10 stabilized Redspine's dark palette, icons, notices and sheets, yet the live desktop, mobile and Android emulator builds still feel wonky, boxy and admin-heavy. This document defines the contract for a **full visual and UX revamp**—still built 100% on the single shared Blood client (`packages/client`, `redspine_client`) plus the thin Web and Android hosts—before any application code is modified.

### Core principles

1. **Obsidian & Crimson Spine (mostly dark, sharp red highlights).** Neutral-warm obsidian surface tiers carry the structure; book, manga and light-novel covers supply the color. One deliberate crimson acts like a silk ribbon bookmark—primary CTA, active spine bar, active tab underline, thin reading-progress bar—never a noisy border around every button or tab.
2. **Surface elevation over wireframes.** Replace the current "box inside box inside box" 1px border aesthetic with distinct flat luminance tiers (`#0F0F12` → `#1A1A20` → `#23232B`) and generous breathing room. Drop outlines on roughly 70% of chrome.
3. **One shared codebase, role-adapted UX.**
   - **Phone & Foldable (`Platform.AndroidApp`, and Web `<980pt`):** Reading and exploring come first. Management stays possible at all times without flipping a global mode switch, living cleanly in `More` and contextual `⋯` sheets so it never crowds reading flows.
   - **Desktop Web Browser (`Platform.Web`, `≥980pt`):** Full library management and curation workbench alongside reading overview—denser tables, collapsible right-hand inspector, bulk actions, metadata provenance diffs, copies/lending/asset inspection, and drag-and-drop import review.
4. **Multi-format by design.** **Books**, **Light Novels**, **Manga**, and **Webtoons** share one calm navigation and visual language without adding four extra top-level tabs. Series-first browsing and format-aware readers fit directly onto existing `Series` / `Work` / `Edition` / `Copy` / `Asset` abstractions.
5. **Press-count discipline.** Every common reading, discovery and management task has an explicit maximum tap/click budget (§6).
6. **Foldable-native and overflow-proof.** Every screen reflows cleanly from a ~344dp folded cover screen through a ~712–840dp square-ish unfolded inner screen to a 1600px+ desktop browser—zero horizontally squished glyphs, clipped inputs, broken proportions, or dead whitespace.
7. **Zero mode-switching friction.** Retire the global `Manage` / `Done` toggle. Navigation stays stable and predictable.

---

## 2. Grounded audit of current UI defects (baseline 2026-12-27)

Every item below was observed in the current build's screenshots (`packages/web/evidence/*.png`, `packages/android/evidence/ux/shots/*.png`) and traced directly to source.

| # | Defect | Where in source | Visible impact |
|---|---|---|---|
| 1 | Horizontal text squishing on Web | `packages/web/web/render.js:958` (`ink.fillText(..., w)` passes box width as `maxWidth`) | Canvas 2D compresses glyph aspect ratio instead of clipping/fading/ellipsizing; distorts `Metadata & cover` on phone Work Detail and crushes `1 library · 0 shelves` into `EPUB 1 · Print 1` on Home |
| 2 | 8 cyclic CSS custom properties | `packages/web/web/admin.css:17-37` (`--line-strong`, `--ink-12`, `--ink-26`, `--cover-line`, `--danger-wash`, `--danger-line`, `--selection`, `--scrim-card` self-reference) | Variables silently fail to resolve, stripping intended hairlines, selection highlights, cover borders and error washes in host CSS |
| 3 | Broken desktop stat-card borders | `packages/client/src/ui.blood:1517-1528` (`ui_dashboard_stats`) | 7-track grid keeps `1pt` vertical divider sticks (`stats-div-1..3`) between already-bordered `ui_stat_card` boxes inside `max_w: 700` + `gap: 18`, making card edges look clipped and misaligned |
| 4 | Leftover bright-cream `Add a book` pill on phone Library | `packages/client/src/ui.blood:2527-2542` (`add_fill_st`) | Uses `bg: ink()` (`#f2eae2`), `radius: 999` and `pad.left: 40.0` (dead gutter from retired CSS mask icon), creating an out-of-place white pill |
| 5 | Clipped Android search placeholder & top-aligned tall buttons | `packages/client/src/ui.blood:406-417` (`ui_field_style`, `py = 15.0`), `ui.blood:2754-2758` (`ui_work_tabs`), Options `Theme` / `Page flow` cells | `Search catalog` placeholder is sliced vertically on Android; tall `44pt` tab and segmented button labels pin to the top edge instead of vertically centering |
| 6 | Unbound brand logo & clipped Android status bar | `packages/client/src/ui.blood:1559-1570` (`ui_logo` uses `ExternalSlot.new(30)`), `packages/android/android/AndroidManifest.xml`, `packages/android/abi.blood:2025-2074` | Android leaves slot 30 empty (blank hole next to `Redspine` in top bar; flat maroon `R` square on Pairing); targetSdk 35 edge-to-edge + `Theme.DeviceDefault.NoActionBar` + inset timing slices the system clock (`9:51`) vertically across Android screenshots |
| 7 | Unlabeled 100%-wide single-bar Reading Activity chart | `packages/client/src/ui.blood:1491-1501` (`ui_dashboard_activity`) | Grid uses `n` equal `1fr` columns (`w: .Fill`), turning 1 active book into an unlabeled full-width crimson brick |
| 8 | Contradictory Work Detail reading status | `packages/client/src/ui.blood:2850-2863` (`ui_work_hero_side`) | Shows `AT A GLANCE: Unread` directly above `Reading progress · 43% read · Currently reading` |
| 9 | Global `Manage` / `Done` toggle | `packages/client/src/ui.blood` (`manage_mode` gating sidebar links and top-bar actions) | Hides `Imports`, `Activity`, `Devices` and `Options` until toggled, leaving a persistent red-bordered `Done` button on every screen |
| 10 | Stacked & duplicated chrome on mobile Work Detail | `packages/client/src/ui.blood:2764-2831` | Shows two stacked top bars (`Redspine \| Refresh \| Done` + `Back to library \| Title \| More`), a sticky bottom bar with a second `More` button, duplicate `Manage`/`Refresh` inside the sheet, and two stacked red `Edit` buttons on `Metadata & cover` |
| 11 | Bulky `Actions` slab & ragged catalog grid rows | `packages/client/src/ui.blood:1129-1149` (`ui_book_card`) | Renders a `44pt` dark `Actions` button below every cover and omits title/author text under fallback covers, causing uneven row heights across adjacent cards |
| 12 | Double active indicator on mobile bottom nav | `packages/client/src/ui.blood:1616-1643` (`ui_mobile_nav_item`) | Draws *both* a red-bordered rectangle around the active tab *and* a tiny red dash floating beneath it |
| 13 | Device name used as Home greeting & telemetry above the fold | `packages/android/abi.blood:2061` | Greets the user as `Welcome back, Android Review` and pushes all book covers off the first phone screen behind stat/readout/empty boxes |
| 14 | Debug-harness feel in native Android reader | `packages/android/core/app.blood:3766-4060` | EPUB renders in flat sans-serif with unstyled headings, `30–32pt` wireframe buttons, inline `Aa` / TOC / Search panels that reflow/push text downward, no progress scrubber, and hardcoded `350×520` PDF fit with directional pan buttons |

---

## 3. Design inspiration and Blood v0.0.25 toolkit alignment

### 3.1 Blood projects on GitHub (directly portable to `pkg/ui`)

- **`anomalyco/crypt` (*Strata × Detent*):** Four crisp flat tonal tiers with 1px hairlines only at genuine container boundaries (never around every button/tab), concentric radii (`inner = outer - inset`), one accent signal, and calm non-blocking notices with Undo.
- **`GabrielCoelhoCruz/systole` (native music player):** Huge crisp cover art on deep neutral charcoal surfaces with a single crimson highlight, quiet sidebar, and a persistent compact "now playing" mini-bar—maps directly to Redspine's **"Currently Reading" mini-bar**.
- **`fairly-certain/cradle`, `goamaan/Vein`, `ferdousbhai/omashop` (same `ui.View<Msg>` API):** Springing active indicator (`v.spring(..., ui.motion.LEAD)`), selection ring inside a reserved gap so marking never shifts layout, `⌘/Ctrl+K` command palette, and cached vector canvas glyphs (`icons.blood`).
- **`tuancookiez-hub/bone-native` & `erkamyaman/blood-native`:** Refined 18–20pt visual marks centered inside invisible `44pt` touch hit boxes (no bulky inflated rectangles), safe window insets, and haptics on direct state toggles.
- **`tunnckoCoreHQ/hyper-blood`:** When the brand accent is red, **use warm amber for warnings and recoverable issues** so brand crimson never blurs into error state.
- **`anomalyco/darkline` & `OneNoted/blood-galley`:** Document-first reading canvas with minimal floating HUD and tabular-numeral status strips.

### 3.2 Book, manga, webtoon and media apps

- **Mihon / Tachiyomi, Kotatsu, Aidoku (manga & comics):** Cover-first `2:3` grid with a slim `3pt` progress bar overlaid along the bottom edge, tiny corner format/unread pills, series-first chapter lists, atmospheric darkened/tinted detail hero, tap-zone floating reader HUD with scrubber, RTL 2-page manga spreads and vertical long-strip webtoon mode.
- **Readest, Apple Books Dark Mode, KOReader (books & light novels):** Warm serif reading face by default with `Serif / Sans / Mono` toggle, low-halation warm-dark and OLED black themes, floating `Aa` bottom sheet with live-preview visual swatches above the sheet, quiet bottom edge progress footer, and PDF night/brightness dimmer.
- **Kavita, Komga, Audiobookshelf, BookLore (self-hosted libraries):** Cover-first Home leading with **Continue Reading** and **Up Next**, one unified library with media-type switching rather than siloed apps, and a richer desktop Web management workbench (dense tables, bulk curation, metadata/asset inspectors).

### 3.3 Blood `pkg/ui` v0.0.25 capabilities to leverage directly

- **`v.stack`:** On-cover progress/badge/overflow overlays in `ui_book_card`, and non-reflowing floating reader HUD + `Aa` sheet overlays.
- **`ui.kit` (`switch`, `segments`, `rolling_number`):** Vertically centered, accessible switches and segmented controls in Options and Reader settings instead of hand-rolled tall bordered boxes.
- **`v.spring` / `shared(tag)`:** Smooth 150–220ms gliding active spine bar, active underline tab bar, and overlay transitions (respecting `.Reduced` / `prefers-reduced-motion`).
- **`ui.tokens.TextOverflow.FadeEnd`:** Clean ellipsis/fade truncation instead of Canvas `fillText` horizontal compression.
- **`v.canvas_static`:** Shared vector stroke icons (`icons.blood`) plus a crisp vector Redspine book-and-crimson-drop emblem so Web and Android render the brand mark identically even before bitmap slots load.

---

## 4. Visual system — "Obsidian & Crimson Spine"

Tokens live in `packages/client/src/theme.blood` and are mirrored verbatim (no self-referential cycles!) in `packages/web/web/admin.css`.

### 4.1 Color tokens and measured contrast (WCAG 2.1)

> **Exact current tokens:** see `packages/client/src/theme.blood` and its contrast tests. Current semantic ink ladder is `INK #F4EFEA`, `INK_SOFT #D8D2CE`, `INK_MUTED #B5B0AD`, `INK_FAINT #948E8C`; washes are solid `BG_WASH`/`BG_WASH_STRONG` tokens. The table below records the design-time palette/roles and measured contrast; where names/values differ, `theme.blood` wins.

| Token | Value | Role | Measured contrast |
|---|---|---|---|
| `bg.void` | `#09090B` | Recessed search wells, input interiors, deep troughs | — |
| `bg.base` | `#0F0F12` | Main app canvas (charcoal obsidian, low halation) | — |
| `bg.rail` | `#141418` | Desktop sidebar, foldable nav rail, mobile bottom bar | — |
| `bg.surface` | `#1A1A20` | Cards, panels, grouped sections (elevated clearly above `bg.base`) | — |
| `bg.elevated` | `#23232B` | Bottom sheets, modals, floating HUD, secondary pills, notices | — |
| `bg.hover` | `#2D2D37` | Pointer hover wash | — |
| `line.subtle` | `rgba(255,255,255,0.06)` | Hairline dividers between rows, tab baselines, floating sheet edges | Decorative |
| `line.strong` | `rgba(255,255,255,0.12)` | Recessed input border, cover inner rim, modal edge | Decorative |
| `line.crimson` | `rgba(229,62,79,0.42)` | Active chip / selected ring only (never around whole nav groups) | Non-text emphasis |
| `ink.primary` | `#F4EFEA` | Warm paper white: titles, active nav/tab labels, primary text | **16.75:1** on `bg.base`, **15.16:1** on `bg.surface` |
| `ink.secondary` | `#B5B0AD` | Authors, body copy, secondary metadata | **8.06:1** on `bg.surface` |
| `ink.muted` | `#948E8C` | Captions, hints, placeholders, inactive icons | **5.37:1** on `bg.surface`, **4.83:1** on `bg.elevated` |
| `red.primary` | `#B82334` | Primary CTA fill (`Resume`, `Read`, `Add book`, `Save`) | `ink.primary` on it = **5.52:1 (AA)** |
| `red.hover` | `#CE2E40` | Primary CTA hover | `ink.primary` on it = **4.50:1 (AA)** |
| `red.pressed` | `#9A1B2A` | Primary CTA pressed | `ink.primary` on it = **7.17:1 (AAA)** |
| `red.signal` | `#E53E4F` | **Non-text marks only:** progress bars, `3pt` active left spine bar, active tab underline, reading dot | **4.23:1** on `bg.surface`, **4.68:1** on `bg.base` (≥3:1 UI component) |
| `red.wash` | `rgba(200,40,56,0.14)` | Soft active nav/chip background tint (no red outline box required) | — |
| `focus` | `#F26B7A` | `2pt` focus-visible ring (`2pt` offset) | **5.90:1** on `bg.surface` |
| `status.ok` | `#4CC38A` | Connected, finished, ready (paired with icon/word) | **7.82:1** on `bg.surface` |
| `status.warn` | `#E5A94C` | Needs review, retry, pending, queued, warnings (distinct from crimson!) | **8.34:1** on `bg.surface` |
| `status.danger` | `#F2726B` | Destructive confirmation / fatal errors only (paired with icon/word) | **6.10:1** on `bg.surface` |

**Reader themes (independent of chrome, selectable in Reader `Aa` sheet and Options):**

| Reader theme | Background | Ink | Contrast / Notes |
|---|---|---|---|
| **Dark (default)** | `#111012` | `#DCD4CB` | **12.94:1** — warm cream-gray, eliminates pure-white halation |
| **OLED Midnight** | `#050506` | `#D6CEC5` | **13.09:1** — near-zero glow for dark rooms / OLED |
| **Warm Charcoal** | `#1C1917` | `#E3DBD2` | Soft espresso-dark alternative for evening reading |
| **Sepia** | `#F4ECD8` | `#2E261E` | Warm paper daylight tone |
| **Paper** | `#FAF8F5` | `#1D1B1A` | Crisp neutral light tone |

### 4.2 Border-reduction rule

- **No 1px border on:** inactive nav rows, book/series cards, inactive tabs, flat utility/quick-action links, list rows inside a grouped panel, or nested metadata rows. Separate them with surface luminance steps (`bg.base` → `bg.surface` → `bg.elevated`), whitespace, and `1px line.subtle` horizontal rules between siblings.
- **Keep 1px hairlines only on:** recessed text inputs (`line.strong`), floating sheets/modals/toasts (`line.strong`), active filter chips (`line.crimson`), and a subtle `line.strong` inner rim around cover art so dark covers never melt into `bg.base`.
- **One crimson CTA per screen.** Secondary actions use flat `bg.elevated` fills or quiet ghost text/icon buttons.

### 4.3 Typography, spacing, radii, icons and motion

- **Typography:**
  - *Brand / Display / Work & Series Titles:* Serif Bold (`26–30pt` hero/screen title, `18–20pt` section heading, `14pt` serif cover fallback title).
  - *UI Chrome / Body / Controls:* Sans (`13.5pt` body, `13pt` medium controls/nav, `11.5pt` captions, `10.5pt` tracked uppercase section overlines). Minimum `11.5pt` for readable metadata on phone (`10.5pt` only for overlines and micro bottom-nav labels).
  - *Metrics / Counts / Percentages / Chapters:* `FACE_TABULAR_MONO` or tabular-width aligned numerals so numbers never jitter when updating.
  - *Codes / ISBN / URLs / SHA-256:* Mono `12pt`.
  - *Reader Prose (EPUB & Light Novel default):* Serif reading face (§9.5), selectable `Serif / Sans / Mono`.
- **Spacing & radii (4pt grid, concentric):**
  - Spacing: `4, 8, 12, 16, 20, 24, 32`.
  - Radii (current tokens): `RADIUS_CONTROL=10` (controls/inputs/chips), `RADIUS_CARD=14` (cards/panels), `RADIUS_INNER=8` (nested rows/inner boxes), `RADIUS_FLOATING=16` (modals/toasts/floating), `RADIUS_SHEET=20` (phone bottom sheets), `RADIUS_COVER=8` (covers), `RADIUS_BADGE=999` (pills/dots).
- **Touch targets:** Minimum `44 × 44 pt` hit box for every interactive touch element on phone/foldable, while keeping visual icons crisp (`18–22pt`) and visual pills compact (`32–36pt` desktop, `36–40pt` visual inside `44pt` hit row on phone).
- **Icons & brand mark:** Keep `packages/client/src/icons.blood` (`24×24` grid, `1.8pt` round stroke) and add missing glyphs: `explore`/`compass`, `series`/`layers`, `manga`/`grid-panels`, `webtoon`/`scroll-vertical`, `light-novel`, `filter`, `sort`, `grid`, `list`, `sliders`/`aa`, `table`, `check-square`, `command`, `logo-redspine` (vector fallback mark matching `assets/redspine-logo.svg` for instant rendering on both hosts while Android also binds bitmap/slot 30).
- **Motion:** Interruptible `120–240ms` utility transitions (`ui.motion.LEAD`/`TRAIL` for active spine bar and tab underline springs, `180ms` fade for floating reader HUD and cover loads, `GLIDE` for sheets). Honor `prefers-reduced-motion` (Web) and `reduce_motion` (Android) by collapsing travel/scale to instant cuts. Zero looping glows or pulses.

---

## 5. Information architecture and multi-format navigation (Books, Light Novels, Manga & Webtoons)

### 5.1 Retire `Manage` / `Done` mode

Remove the global `manage_mode` gate from the navigation chrome. Every action belongs to its natural location:
- Browsing/reading stays calm by default—no red `Done` button sitting on top of Home or Library.
- On **Web**, `Imports`, `Activity`, `Requests`, `Devices & Sync` and `Options` are always visible in the sidebar `MANAGE` section.
- On **Phone/Foldable**, those same screens are always 2 taps away inside `More` (with an amber count badge on `Imports` when items need review, and a quiet dot on `Activity` when jobs run/fail).
- Destructive actions (delete book, revoke device, reject import) still live behind explicit confirm sheets with consequence copy—safety comes from confirmation, not hiding half the app behind a mode switch.

### 5.2 Multi-format taxonomy (harmonized with [02-domain-model](02-domain-model.md))

Redspine's existing domain model already separates `Work`, `Edition`, `Copy`, `Asset` (with `cbz`/`cbr` and `fixed_pages` reserved) and `Series` / `WorkSeries`. To prepare cleanly for Manga, Webtoons and Light Novels without splitting the app into four sub-libraries:

- Add a `media_kind` classification (derived/user-overridable on `Series` and `Work`):
  - `book` *(default)* — standalone prose fiction/nonfiction, PDFs, essays.
  - `light_novel` — serialized illustrated prose novels (`EPUB`/print) organized into **Series → Volumes** (`Vol. 1, Vol. 2, ...`), with illustrator credits and color-insert lightboxes.
  - `manga` — paged sequential art (`CBZ`/`CBR`/`PDF`), organized into **Series → Volumes / Chapters**, RTL by default with optional LTR and 2-page spread modes.
  - `webtoon` — vertical long-strip comics (`CBZ`/image sequences), organized into **Series → Episodes / Chapters**, seamless continuous vertical scroll.
  - *(Extensible later to `comic` / `audiobook` using the same slot.)*
- **Standalone works vs. Series-first grouping:**
  - In `Library`, offer a 1-tap **"Group by series"** toggle: **ON by default** when viewing `Manga`, `Webtoons` or `Light Novels` (so 60 chapters/volumes never flood the grid), and **optional** for `All` or `Books`.
  - A series card looks like a unified stacked cover (subtle offset backing edge + `14 vols · 3 unread` or `Ch. 42 / 118` micro-pill) and opens **Series Detail** directly rather than dumping users into Chapter 37's metadata page.
- **Media-Type Switcher (NOT 4 extra bottom tabs):**
  - Inside `Library`, a single-row scrollable **Media Type strip** sits directly below Search: `All · Books · Light Novels · Manga · Webtoons` (empty unconfigured formats stay collapsed/hidden until populated or pinned in Options, keeping day-one book users clean).

### 5.3 Navigation anatomy by device class

```text
PHONE / FOLDED (<640dp) — 4-tab bottom bar (reading & exploring first)
┌──────────────────────────────────────┐
│ [emblem] Library          [⌕] [+] [●]│  <- 52pt single top bar (borderless icons)
│  Search…                             │
│  [All] [Books] [LN] [Manga] [Webtn]  │  <- 1-tap scrollable media strip
│  ... cover grid ...                  │
├──────────────────────────────────────┤
│  ▬                                   │  <- single 2pt top crimson bar on active tab
│  Home     Library   Explore   More   │  <- 56pt + bottom safe inset, no border boxes
└──────────────────────────────────────┘

FOLDABLE OPEN / TABLET (640–979dp) — 72pt Left Navigation Rail (saves vertical height!)
┌──────┬───────────────────────────────┐
│ [R]  │  Continue Reading · Up Next   │
│ Home │  ... 3–4 col cover grid ...   │
│ Lib  │                               │
│ Expl │                               │
│ ──── │                               │
│ Imp  │                               │
│ Act  │                               │
│ More │                               │
└──────┴───────────────────────────────┘

DESKTOP WEB (≥980dp) — 240pt Left Sidebar (full management workbench)
┌─────────────────┬──────────────────────────────────────────────┬─────────────┐
│ [R] Redspine    │  Library  1,248 items   [Grid|List|Table] [+ │ (≥1360pt)   │
│ [Search…   ⌘K]  │  Filters · Group by series · Sort · Select   │ Right       │
│                 │  ... 4–7 col cover grid OR dense table ...   │ Inspector   │
│ BROWSE          │                                              │ (340pt,     │
│ ▌ Home          │                                              │ collapsible)│
│   Library       │                                              │             │
│   Series        │                                              │             │
│   Shelves       │                                              │             │
│                 │                                              │             │
│ MEDIA           │                                              │             │
│   Books      42 │                                              │             │
│   Light Nov. 12 │                                              │             │
│   Manga       8 │                                              │             │
│   Webtoons    3 │                                              │             │
│                 │                                              │             │
│ LIBRARIES       │                                              │             │
│ ▸ Personal   42 │                                              │             │
│                 │                                              │             │
│ MANAGE          │                                              │             │
│   Imports   [2] │ <- amber badge when needs_review > 0         │             │
│   Activity   •  │ <- dot when running/failed                   │             │
│   Requests      │                                              │             │
│   Devices       │                                              │             │
│   Options       │                                              │             │
│ ─────────────── │                                              │             │
│ [mini-cover]    │ <- Systole-style "Currently Reading" bar     │             │
│ [L] luis    [→] │ <- compact single-line account row           │             │
└─────────────────┴──────────────────────────────────────────────┴─────────────┘
```

- **Phone bottom bar tabs (4 tabs, max 1-word labels):**
  1. **`Home`** — Continue Reading (across Books/LN/Manga/Webtoons), Recently Added; Up Next in Series is deferred (design 13 §6).
  2. **`Library`** — Search + Media Type strip + quick filter pills + Cover Grid/List.
  3. **`Explore`** — Shelves, Series index (essential for Manga/Webtoons/LN), Authors, Genres, and (if enabled) Requests—elevating discovery to 1 tap instead of hiding it inside a filter sheet.
  4. **`More`** — Secondary management hub (clean bottom sheet or pushed list): `Imports` (amber pending badge), `Activity` (running/failed dot), `Devices & Sync`, `Options & Reader Settings`, `Account`, plus quick `+ Add book / Upload file`.
- **Pushed screens** (`Book Detail`, `Series Detail`, `Import Review`, `Edit Metadata`): Hide the global top bar and bottom navigation completely. Show **one** clean `52pt` top bar: `←` back icon (`44pt` hit), truncated title, and `⋯` overflow menu.
- **Desktop active nav row:** `3pt` vertical `red.signal` "spine" bar on the left edge + `red.wash` fill, zero outer border box.
- **Mobile active tab:** `red.signal` icon + `ink.primary` label + single `2pt` top `red.signal` indicator bar.

---

## 6. Press-count and interaction efficiency budgets

Every frequent task has an explicit press ceiling (measured from app open or current primary screen, excluding text typing):

| # | User task | Current presses | Target presses | Mechanism |
|---|---|---:|---:|---|
| 1 | Resume current book / chapter from launch | 2–3 | **1 tap** | Home above-the-fold Continue Reading hero CTA + desktop sidebar mini-bar |
| 2 | Open & start reading from Library | 3 | **2 taps** *(1 tap quick-resume)* | Tap card → tap hero `Read`; optional quick-resume badge on in-progress covers |
| 3 | Switch media type (`Books` ↔ `Manga` ↔ `Webtoons` ↔ `LN`) | 3+ *(not modeled)* | **1 tap** | Scrollable Media Type strip directly below Library search (Web sidebar `MEDIA`) |
| 4 | Search & open a title | 3–4 | **2 taps** *(phone)* / **1 shortcut** *(Web)* | Live/Enter search (remove mandatory separate `Search` button); `⌘K` or `/` on Web |
| 5 | Add / remove a book from a Shelf | 3–4 | **2 taps** | Card corner `⋯` or long-press → tap shelf pill; or Detail `Shelf` icon → toggle (with Undo notice) |
| 6 | Browse by Shelf or Series | 3–4 *(inside Filters)* | **1–2 taps** | Dedicated `Explore` tab on phone/foldable; direct `Series` / `Shelves` links on Web |
| 7 | Upload a file (EPUB / PDF / CBZ) | 3–4 | **2 taps** *(phone)* / **1 action** *(Web)* | Top-bar `+` → Upload file on phone; window drag-and-drop or `+ Upload` on Web |
| 8 | Approve a staged Import (Web) | 3 | **1–2 clicks** | Always-visible `Imports` nav + split review list with inline `Approve` / `Review` |
| 9 | Adjust Reader `Aa` theme / font | 2–3 *(reflows blindly)* | **2 taps** | Center tap → `Aa` floating bottom sheet with live text visible above |
| 10 | Bookmark current page in Reader | 2 | **2 taps** *(opt. 1)* | Top HUD Bookmark icon toggles crimson (optional top-right corner tap zone later) |
| 11 | Reach Devices / Options / Activity | 3–4 *(if Manage off)* | **1 click** *(Web)* / **2 taps** *(phone)* | Always-visible Web sidebar `MANAGE`; `More` → destination on phone |
| 12 | Edit book metadata | 3–4 | **1–2 clicks** *(Web)* / **2 taps** *(phone)* | Direct hero / right-inspector `Edit` on Web; Detail `⋯` → Edit on phone |

---

## 7. Adaptive layouts, foldables (closed & open) and overflow laws

### 7.1 Five adaptive window classes

| Class | Width | Typical devices | Navigation shell | Library layout | Detail layout | Overlays | Reader layout |
|---|---|---|---|---|---|---|---|
| **1 — Ultra-compact** | `<380dp` | Galaxy Z Fold cover (`~344dp`), `360×740` phones | 4-tab bottom bar (`10.5pt`, 1-word labels), `12pt` gutters, icon-only top bar trailing actions | Fluid 2-col cover grid, horizontal-scroll media/filter strips | Single column centered hero, 4-icon action row, 1-word scrollable tabs | Bottom sheet (`max_h: 88vh`, `12pt` side pad) | Single column, tighter `16pt` prose margins, single-page Manga |
| **2 — Phone** | `380–639dp` | Standard phones, Pixel Fold closed (`~411dp`), phone landscape | 4-tab bottom bar, `16pt` gutters | Fluid 2-col portrait / 3-col landscape grid | Centered hero (`140×210` cover), full-width crimson CTA, 4-icon row, 1-word underline tabs | Bottom sheet (`max_h: 85vh`) | Single column EPUB/LN (`24pt` margins), single-page Manga, full-width Webtoon |
| **3 — Foldable Open / Tablet** | `640–979dp` | Z Fold / Pixel Fold inner (`~690–840dp` square-ish), mini tablets | **72pt Left Navigation Rail** (frees ~60pt vertical space on square screens!) | Fluid 3–4 col cover grid or spacious list | **2-pane split:** left sticky `38–42%` cover/hero/CTA, right independent-scroll `58–62%` tabs or chapter list | Centered dialog (`max_w: 520pt`, `max_h: 82vh`) | **2-col EPUB/LN or 2-page RTL Manga spread** with **`36–48pt` center hinge gutter**; Webtoon centered `max_w: 600pt` strip |
| **4 — Desktop Web** | `980–1359dp` | Laptops, half-screen browser | `240pt` Left Sidebar + `Currently Reading` mini-bar | 4–5 col grid, List, or **Dense Table View** + bulk actions | Side-by-side hero (`176×264` cover) + wide workbench tabs | Centered modal (`460–560pt`) | Web preview / reading overview |
| **5 — Wide Desktop Web** | `≥1360dp` | Desktop monitors | `240pt` Left Sidebar + `Currently Reading` mini-bar | 5–7 col grid or Dense Table + collapsible **`340pt` Right Inspector Pane** | Side-by-side hero + 2-column metadata/claims diff & copies panels | Centered modal (`480–620pt`) | Web preview / reading overview |

### 7.2 Fold / unfold continuity contract

Building on Redspine's live `ViewportChanged` and `reader_layout_viewport` pipeline ([research 10](../research/10-scrolling-and-reader-patterns.md)):
1. Folding or unfolding **never** resets the current route, selected work/series, active search query, filters, or unsaved form draft.
2. Active overlays morph cleanly in place between bottom sheet (`<640dp`) and centered dialog (`≥640dp`) without dismissing.
3. Readers relayout at the live `WxH` viewport and preserve the exact canonical reading anchor (`epub_text_v1` code point offset, PDF page + zoom/scroll fraction, Manga chapter + page, Webtoon episode + scroll offset).
4. **Hinge-aware spread rule (Class 3):** When viewport width is `≥640dp` and aspect ratio is near-square (`w / h` between `0.75` and `1.45`), EPUB/LN 2-column spreads and Manga 2-page spreads insert a `36–48pt` center gutter so text lines and speech bubbles never sit on the physical crease (with a 1-tap toggle back to single column in `Aa`). Future Android `WindowInfoTracker` / folding-feature JNI integration can supply exact physical hinge bounds; until then, center-splitting the inner screen works reliably across foldables.

### 7.3 Six ironclad overflow and reflow laws

1. **Never squish glyphs horizontally.** Remove `w` as the 4th `maxWidth` argument to `ink.fillText` in `packages/web/web/render.js:958`. Measure/clip cleanly to the box and truncate with ellipsis or `ui.tokens.TextOverflow.FadeEnd`.
2. **Intrinsic cover-grid math.** Never hardcode `132pt`/`140pt` card widths. Compute `card_w = (avail_w - gutter * 2 - gap * (cols - 1)) / cols` and `cover_h = card_w * 1.5` so covers fill Class 1 (`344dp`) through Class 5 (`1600dp+`) with balanced margins and uniform row baselines.
3. **Fixed-height vertically centered controls.** Use `h: .Fixed { pt: 44.0 }` with modest `pad.y: 8–10pt` and explicit vertical centering on fields, tabs and segmented controls—never `pad.y: 15.0` (which clips Android text inputs). Verify at `100%` and `130%` system font scale.
4. **Bounded horizontal strips for uneven labels.** Media-type pills, quick filters, and tab labels that can grow across languages/formats use horizontal scroll or wrapping—never force wildly uneven strings (like `Metadata & cover` vs `Copies`) into equal `1fr` cells.
5. **Short-viewport and IME-safe overlays.** Bound scrollable sheet bodies by `min(content_h, avail_vh - header_h - footer_h - inset_top - inset_bottom - ime_h)` so `Save` / `Show N books` footers never get pushed off-screen on short square unfolded screens or with the keyboard open.
6. **Live edge-to-edge WindowInsets on every Android surface.** Refresh `systemBars | displayCutout | ime` insets on attach, fold/unfold and rotation, and apply them consistently to **both** the shared `redspine_client` shell and native Pairing/Reader screens—fixing the sliced status bar clock.

---

## 8. Platform role split: Desktop Web management workbench vs. Phone/Foldable reading companion

| Area | Phone & Foldable (`Platform.AndroidApp` / `<980pt`) | Desktop Web (`Platform.Web`, `≥980pt`) |
|---|---|---|
| **Primary job** | Read and explore effortlessly; quick triage on the go | Curate, catalog, enrich, troubleshoot and manage the library of record |
| **Navigation** | 4-tab bottom bar (`Home · Library · Explore · More`) or 72pt foldable rail; `Imports`/`Activity`/`Devices`/`Options` inside `More` | Full `240pt` sidebar: `BROWSE`, `MEDIA`, `LIBRARIES`, always-visible `MANAGE`, `⌘K` search trigger, `Currently Reading` mini-bar |
| **Home** | **Reading Hub:** Continue Reading hero above the fold, Recently Added covers, compact real count strip (Up Next deferred; current layout per design 13 §3.2) | **Hub + Server Health:** Continue Reading + Recently Added **plus** a compact **Server & Curation Strip** (pending imports link, running/failed jobs, format/storage breakdown, last reader sync age) |
| **Library** | Cover Grid (default) + List; Media Type strip; quick filter pills; `⋯` / long-press quick sheet; `+` upload/add | Grid + List + **Dense Management Table** (sortable columns: Title, Series, Media, Format, Status, Rating, Copies, Added); **Multi-select Bulk Actions bar** (Shelf, Library, Re-enrich, Mark read, Delete); collapsible **Right Inspector Pane** (`≥1360pt`); `⌘K` & `j/k/Enter/Esc` roving cursor |
| **Book / Series Detail** | Current built Book Detail: shared hero, `Read/Continue` handoff, About/Reading/Copies/Metadata tabs, Physical/Digital cards, contextual bottom bar (design 13 §3.4); 4-icon strip/Series Detail with Chapters tab remain target/future | Same calm hero **plus** inline **Side-by-Side Metadata Claims & Lock Diff** (provider comparison with 1-click Accept & Lock), **Editions/Copies/Lending/Asset Inspector** (SHA-256, byte size, `coord_space`/`coord_version`, replace cover, download), and quick edit forms without nested sheets |
| **Imports & Acquisition** | Clean staged list inside `More → Imports`; tap to inspect/approve/reject; SAF upload picker with progress/Cancel | **Drag-and-drop anywhere on window**; split **List + Review Workbench** with inline metadata edit, duplicate warning comparison, `Approve` / `Reject` actions, auto-approve toggle, and IRC acquisition request panel |
| **Devices, Sync & Options** | Compact reader appearance defaults, app update check (`update.json`), paired device status & unpair | Full device management table, pairing code/URL card, sync log position/archive & compaction controls, IRC & metadata provider keys/toggles |
| **Keyboard vs. Touch** | `44pt` touch targets, long-press/swipe-friendly sheets, Back stack handling, haptics on toggles | `:focus-visible` `2pt` ring, `⌘/Ctrl+K` palette, `/` search, `?` shortcut help, `j/k` selection, `Enter` open, `Esc` close |

*Constraint:* Management actions remain functionally available on Android (existing Phase 4 native upload/cover/download/share bridges stay intact). The difference is **information density and visual priority**, not locking features out.

---

## 9. Screen-by-screen visual and component specifications

> **Target-spec note (2026-12-27):** §6–§9 preserve the original revamp target and visual rationale; where they conflict with the built UI, [design 13 §3](13-screen-catalog.md#3-screen-catalog) is current (e.g. four-tab shell, Home/detail layouts, Explore order, no Series Detail or Up Next yet, radii/inspector thresholds above). Key inline deltas are noted below.

### 9.1 Home

- **Greeting:** Current built UI greets with `Welcome back, <account name>`; on Android app shell it falls back to `Your library` when the account label is a device/generic reader name — never shows `Android Review`. (`Good evening, luis` was a mockup example, not current copy.)
- **Summary strip:** Current phone (<680) shows a real four-part strip **Books · Reading · Finished · Shelves**; two-column layouts show Collection Overview + Shelves rail instead. The early target's `14 notes` metric is not shown because it was not a real overview count.
- **Hero — Continue Reading (above the fold on phone, foldable and Web):**
  - Flat `bg.surface` card (no outer wireframe border) with a subtle dark-crimson left-edge tint fading into `#1A1A20`.
  - `2:3` cover, Serif title, author/series/chapter subtitle (`Ch. 42 · 43% · 128 pages left`), `4pt` `red.signal` progress bar, and one solid `red.primary` **`Resume Reading`** button (direct native reader launch on Android).
  - If multiple works/series are in progress, show secondary cards beside/scroll horizontally on wider screens.
- **Up Next in Series — deferred / not rendered:** horizontal cover row for the next unread volume/chapter remains future work until real chapter/series progress data exists (design 13 §6). Do not add placeholder Up Next rows.
- **Recently Added:** Fluid cover row/grid with ghost `View all →` link.
- **Web-only Server & Curation Strip:** Compact horizontal strip (`2 imports need review →`, `0 failed jobs`, `EPUB 41 · PDF 7 · CBZ 0`, `Last sync 4m ago`).
- **Reading Progress Breakdown (replaces broken full-width red bar):** Labeled horizontal mini-rows (`max 5`), each showing `short title` · fixed-height `4pt` `red.signal` track bar · right-aligned tabular `%`. Hide the section cleanly when empty instead of stacking empty boxes.
- **Compact Utility Links:** Quiet ghost/pill links (`+ Add book`, `Upload file`, `Pair reader`) instead of 4 giant competing boxes.

### 9.2 Library and redesigned book / series cards

- **Unified borderless toolbar:**
  - Recessed `bg.void` search field (leading search icon, clear action, Enter/submit) **plus the current explicit `Search` button** (the mockup's “drop Search button” was not adopted).
  - Trailing compact icon controls (`Filter` with crimson count dot, `Sort`, `Grid/List[/Table]`, crimson `+` Add/Upload button—**identical crimson style on phone and desktop**).
  - Directly underneath: single-row scrollable **Media Type strip** (`All · Books · Light Novels · Manga · Webtoons`), followed by quick filter pills (`Reading`, `Unread`, `Group by series`, plus removable active filter chips).
- **Book Card (`ui_book_card`, built with `v.stack`):**
  - `2:3` cover container (`RADIUS_COVER=8`, `clip_children: true`, soft shadow, subtle inner rim):
    - *Real cover:* clean aspect-ratio fit matted gracefully on `bg.rail` (no harsh white borders peeking around transparent PNGs).
    - *Procedural hardcover fallback:* cloth-bound texture tiers with `8pt` darker spine crease + highlight groove, subtle top/bottom foil hairlines, centered Serif title and muted author.
    - *On-cover overlays:*
      - Bottom edge: `3pt` full-width `red.signal` progress bar (only when `0% < progress < 100%`).
      - Top-left: tiny translucent obsidian micro-pill (`EPUB`, `PDF`, `CBZ`, or emerald `✓` when finished) at `10pt`.
      - Top-right: quiet translucent `⋯` icon button (`28pt` visual inside `44pt` touch hit) opening the quick-actions sheet (Open, Resume, Add/Remove Shelf, Edit, Download/Share). **Deletes the `44pt` `Actions` slab under every card.**
  - **Below every cover (both real and fallback):** Fixed-height 2-line title (`13.5pt` semibold `ink.primary`) + 1-line author (`11.5pt` `ink.secondary`) so adjacent cards align identically.
- **Series Card (for Manga, Webtoons, Light Novels, grouped Books):**
  - Visually offset subtle backing card edge (`2pt` right/top stack cue) signifying multiple entries.
  - Top-left pill shows count (`14 vols` or `118 ch`) with `3 unread` dot when unread chapters exist.
  - Bottom progress bar shows overall series completion; subtitle shows `Next: Ch. 43` or `Vol. 4 of 12`.

### 9.3 Explore (new phone & foldable primary tab)

- **Current built Explore (design 13 §3.5):** `Browse by format` 2×2 vector-art media tiles (Books/Light Novels/Manga/Webtoons), conditional recent Book requests queue with actions, Libraries & shelves rows with real counts, Series rows, Authors/Genres grids (max 8 each); always single-column stacked cards. Media-kind selection is not yet a server catalog partition.
- Original target: gives discovery a dedicated 1-tap surface instead of hiding Shelves/Series/Authors/Genres inside a filter popup.
- Flat grouped sections on `bg.base`:
  - **Series** — horizontal cover shelf / grid filterable by media kind (critical for Manga/Webtoons/Light Novels).
  - **Shelves & Libraries** — clean hairline-separated rows with stacked mini-covers and right-aligned tabular counts, plus `+ New shelf`.
  - **Authors & Genres** — clean pill/index rows with counts.
  - **Requests** *(only when IRC acquisition is enabled on the server)* — quick search/request entry point and active status.
- On Desktop Web, these same destinations live directly under `BROWSE` (`Series`, `Shelves`) and `LIBRARIES` in the persistent sidebar.

### 9.4 Book Detail and Series Detail

> **Current built detail (design 13 §3.4):** Phone has a pushed Back + short title + ⋯ More top bar and a contextual sticky bottom action bar on Android (Read/Continue), missing-ebook Request, or editing Cancel/Save; no 4-icon action row and no separate Series Detail page (Series tab/Chapters mode is future). About contains Physical/Digital status cards, Manage copies/Reading details, synopsis/facts and shelves; tabs are About/Reading/Copies/Metadata; fold layout uses a 248pt identity pane. The bullets below are the original target for unresolved/adjacent work.

- **Single top bar:** `←` back icon (`44pt` hit), truncated title on scroll, `⋯` overflow menu (`Refresh`, `Edit metadata`, `Delete`). No second top bar; no duplicate bottom `More`.
- **Atmospheric borderless hero:** Subtle dark-crimson (or darkened cover-derived) vertical gradient fading seamlessly into `bg.base`.
  - *Desktop / Foldable Open left pane:* `2:3` cover, Serif title (`24–28pt`), author/illustrator, series link (`Book 2 of Earthsea ›`), year/rating (`★ 4.4 · 1965`), **truthful status pill** derived directly from `work_reading` (`In progress · 43%` / `Finished` / `Unread`—fixes the contradictory `Unread` bug), primary `red.primary` CTA (`Read` / `Continue · 43%` on Android; `Download` / `Edit` on Web), and inline ghost icon buttons.
  - *Phone:* Centered `140×210` cover, centered title/author/status, one full-width crimson primary CTA, and a clean 4-column borderless **icon-action row** (`Shelf`, `Download`, `Share`, `Edit`). Reserve the sticky bottom bar **only** while actively editing (`Cancel` / `Save changes`).
- **Spring-underlined single-word tabs** (zero boxes, zero horizontal squishing):
  - *Standalone Book:* **`About` · `Reading` · `Copies` · `Metadata`** (shortening `Metadata & cover` → `Metadata` eliminates wrapping and squishing).
  - *Series (Manga / Webtoons / Light Novels):* **`Chapters` (or `Volumes`) · `About` · `Copies` · `Metadata`**, with sort toggle (`Newest / Oldest`), unread filter, and per-chapter progress/check indicator + 1-tap `Read Next Unread` hero button.
  - `2.5pt red.signal` underline glides via `v.spring(..., ui.motion.LEAD)` over a `1px line.subtle` baseline.

### 9.5 Native Android reader sanctuary (EPUB, Light Novel, PDF, future Manga & Webtoon)

All reader modes share the same non-reflowing **`v.stack` floating HUD** architecture: center tap toggles translucent `bg.elevated` (`#18181EE6`) top and bottom overlays (`180ms` fade) with **zero text reflow**.

- **Top HUD:** `←` back icon, truncated title + current chapter, `Bookmark` toggle icon (turns `red.signal` when active), `Aa` / display-settings icon.
- **Bottom HUD:** Interactive **crimson progress scrubber** with tabular readout (`Ch. 2 · 43% · p. 12 of 28`), above a borderless 4-icon row (`Contents`, `Search`, `Marks`, `Highlight`) with `44pt` hit areas.
- **Dismissed state:** Pure edge-to-edge media with one quiet `10.5pt` margin readout (`The Quiet River · 43%` at ~45% opacity).
- **Floating `Aa` bottom sheet (`~42%` screen height, live text visible above):**
  - Rounded visual **Theme Swatches** (`OLED`, `Dark`, `Warm`, `Sepia`, `Paper`) with a `red.signal` selection ring.
  - **Typeface** selector (`Serif` default, `Sans`, `Mono`).
  - `ui.kit.segments` for `Scroll | Pages` and (when unfolded) `1-Col | 2-Col`.
  - Clean `- / value / +` steppers for font size, line height (`1.55x` default), and margins (`24pt` default).
- **Semantic EPUB & Light Novel typography:** Wire block roles (`heading`, `subheading`, `blockquote`, `italic`, `bold`, `image`) from `dom.blood`/`layout.blood` into `app.blood` so chapter titles have scale/whitespace, blockquotes get a `2pt red.signal` left rule, and inline LN color plates open in a full-screen pinch-zoom lightbox.
- **PDF reader:** Compute dynamic fit from live `vw`/`vh` minus safe insets (removing hardcoded `350×520`), add a **Night / Brightness Dimmer** toggle so white PDF pages stay comfortable in a dark room, and move `Contents`, `Search` and `Zoom` into the floating HUD (replacing bulky bottom directional pan buttons).
- **Future Manga reader (Phase 5):** `CBZ`/`CBR` paged mode, **RTL default** with LTR toggle, tap zones (`left`/`right`/`center`), optional margin auto-crop, brightness dimmer, and 2-page spread on unfolded foldables (respecting cover/single-page pairing and center hinge gutter).
- **Future Webtoon reader (Phase 5):** Seamless zero-gap continuous vertical strip (preloaded viewport window, capped at `max_w: 600pt` centered on wide/unfolded displays), auto-hiding HUD on scroll, edge brightness/dimmer, and smooth episode-to-episode handoff.

### 9.6 Imports, Activity, Devices, Options, Login & Pairing

- **Grouped flat rows:** Replace bordered cards nested inside bordered panels with a single `bg.surface` panel containing flat rows separated by `1px line.subtle` hairlines, compact amber/emerald/coral status pills, and direct action buttons.
- **Options:** Use vertically centered `ui.kit.segments` and `ui.kit.switch` for reader theme, page flow, auto-approve, and provider toggles.
- **Brand emblem on Android Pairing & top bar:** Render the real Redspine book-and-crimson-drop emblem (vector mark in `icons.blood` + bitmap slot 30 binding on Android), subtle dark-crimson ambient top gradient, and remove redundant outer wireframe box borders on the Pairing card.

---

## 10. Phased implementation roadmap and QA verification matrix

| Phase | Scope | Key files | Exit checks |
|---|---|---|---|
| **Phase 1 — Bug fixes & rendering hygiene** | Fix Web `fillText` squishing; fix 8 cyclic CSS vars; fix `ui_dashboard_stats` divider collision; delete `add_fill_st` white cream pill; fix Android `ui_field_style` clipping & tall button vertical centering; unify `ui_book_card` baselines; sync Work Detail status pill with `work_reading`; bind logo slot 30 / vector emblem on Android; fix Android status bar edge-to-edge top inset; replace `Android Review` greeting | `packages/web/web/render.js`, `admin.css`, `packages/client/src/ui.blood`, `icons.blood`, `packages/android/abi.blood`, `RedspineActivity.java`, `AndroidManifest.xml` | Zero squished labels, zero cyclic CSS vars, Android status bar clock unclipped, logo visible on Android, field placeholder unclipped, client/Android/Web smoke green |
| **Phase 2 — Obsidian & Crimson tokens + adaptive shell** | Apply Obsidian & Crimson palette + border-reduction rules; mirror tokens cleanly in `admin.css`; add contrast tests for all new pairs; retire global `Manage`/`Done` toggle; implement 4-tab phone bottom bar, `72pt` foldable nav rail, `240pt` Web sidebar with `Currently Reading` mini-bar, and single top bar on pushed screens | `packages/client/src/theme.blood`, `ui.blood`, `model.blood`, `model_tests.blood`, `packages/web/web/admin.css` | Contrast tests green; no `Manage`/`Done` gate; all routes reachable in ≤2 taps (phone) / 1 click (Web); no clipped labels at `344dp` |
| **Phase 3 — Reading-first Home, Library, Explore, Detail & Web workbench** | Cover-first Home + labeled progress rows + Web health strip; `v.stack` cover cards (bottom `3pt` bar, corner pill, `⋯` replacing `Actions` slab, upgraded hardcover fallbacks); `Explore` tab; atmospheric Book Detail + 1-word spring-underlined tabs + 2-pane foldable split; Web Dense Table view, Bulk Actions bar, collapsible Right Inspector, `⌘K` palette & roving cursor | `packages/client/src/ui.blood`, `model.blood`, `icons.blood`, `packages/web/web/host.js` | Press-count budgets (§6) verified; 2-pane split at `712×840`; Web table/bulk/inspector/palette functional; existing upload/cover/share bridges preserved |
| **Phase 4 — Native Android reader sanctuary & foldable spreads** | Default reading Serif face + semantic headings/blockquotes/emphasis; `v.stack` floating translucent HUD + interactive progress scrubber; floating `Aa` sheet with swatches + `ui.kit.segments`; dynamic viewport PDF fit + night dimmer; foldable 2-col spread + `36–48pt` center hinge gutter | `packages/android/core/app.blood`, `layout.blood`, `dom.blood`, `packages/android/abi.blood` | Zero reflow when toggling `Aa`/TOC/Search; PDF fills live viewport; hinge gutter splits cleanly on unfolded resize; reader runtime tests green |
| **Phase 5 — Multi-format ingestion & reader expansion** *(post-revamp feature track)* | `media_kind` (`book`, `light_novel`, `manga`, `webtoon`) metadata/API/facets; Series → Volumes/Chapters detail mode & `Group by series`; `CBZ`/`CBR` server ingest & analysis; RTL paged + 2-page Manga reader; seamless vertical long-strip Webtoon reader; LN illustration lightbox | `packages/server`, `packages/client`, `packages/android` | Sample Book, LN, Manga & Webtoon series ingest, group cleanly in Library, and read natively across closed/open foldables |

### Verification matrix (required before claiming each phase done)

- **Automated unit checks:** `theme.blood` WCAG contrast suite (every text pair ≥ 4.5:1, UI mark ≥ 3:1); `model_tests.blood` covering `media_kind` filtering, series grouping, notice queue, and press-path state transitions; Android core tests.
- **Web real-browser smoke captures** (verifying zero squished glyphs, overflow, contrast and layout proportions):
  - `344 × 882` (Galaxy Z Fold closed cover)
  - `390 × 844` (standard phone)
  - `712 × 840` & `840 × 712` (unfolded foldable portrait & landscape)
  - `1280 × 800` & `1600 × 960` (laptop & wide desktop Web with Right Inspector)
- **Android emulator UX & reader suites:** closed + unfolded `wm size` resize continuity test, live WindowInsets status/nav bar clearance check, `44pt` touch-target audit, reduced-motion instant-cut check, and `130%` font-scale smoke.

---

## 11. Decisions — locked (2026-12-27)

1. **Phone & foldable navigation — Locked:** **4-tab bottom bar (`Home · Library · Explore · More`)** when phone is closed (`<640dp`); **small `72pt` left sidebar navigation rail** when unfolded (`640–979dp`); **`240pt` full sidebar** on desktop Web (`≥980dp`).
2. **Web desktop workbench extras — Locked:** Include Dense Table view, collapsible Right Inspector pane, Multi-select Bulk Actions, and `⌘K` Command Palette in **Phase 3**.
3. **Android EPUB serif font — superseded implementation:** bundle an open-source reading serif (Literata/Source Serif 4) was never implemented; current Android reader uses the platform `Typeface.SERIF` with regular weight 400 (`text_android.c` slot 5), plus Serif/Sans/Mono typeface picker. Bundling a font remains optional future polish.
4. **Library series grouping default — Locked:** **Auto-group by Series for Manga, Webtoons and Light Novels**, with a 1-tap toggle for Books.

---

## 12. Implementation & Verification Log (2026-12-27)

- **Completed:**
  - **Phase 1 — Bug fixes & rendering hygiene:** Fixed 8 cyclic CSS vars in `packages/web/web/admin.css`, removed horizontal glyph squishing in `packages/web/web/render.js`, fixed cover `<img>` occlusion on Web by placing metadata/actions below covers in `ui_book_card`, replaced `Android Review` greeting, added `ui_icon_button` helper for labeled icon-only controls (`aria-label`), fixed Android status-bar edge-to-edge/cutout config in `RedspineActivity.java`, and centered table `STATUS`/`RATING` + `⋯` controls.
  - **Phase 2 — Obsidian & Crimson tokens + adaptive shell:** Full Obsidian & Crimson palette + contrast checks in `packages/client/src/theme.blood` and `admin.css`, vector icons/logo in `icons.blood`, retired global `Manage`/`Done` toggle, 4-tab phone bottom bar (`<640dp`), `72pt` foldable left rail (`640–979dp`), and `240pt` desktop Web sidebar (`≥980dp`).
  - **Phase 3 — Reading-first Home, Library, Explore, Detail & Web workbench:** Reading-first Home with single-line tabular summary strip and Web-only `SERVER & CURATION` strip, `Explore` tab, atmospheric Work Detail with single-word tabs and foldable `2`-pane split (`712×840`), desktop `Grid | List | Table` switcher, multi-select bulk actions (collection/delete), collapsible Right Inspector (`≥1360pt`; implemented at **320pt**), and `⌘/Ctrl+K` command palette.
  - **Phase 4 — Native Android reader sanctuary & foldable spreads:** Obsidian & Crimson palette + vector Redspine emblem on Pairing screen (`packages/android/core/app.blood`), regular Serif weight 400 (`text_android.c` slot 5), semantic `block_kind`/`is_bold`/`is_italic` propagation (`layout.blood` → `reader.blood` → styled headings/crimson-ruled blockquotes/code/lists), 5 reading themes (`0=Dark`, `1=Sepia`, `2=Paper`, `3=OLED`, `4=Warm`) + `Serif/Sans/Mono` typeface picker synced across `redspine_client` Options and `abi.blood`, zero-reflow `v.stack` floating HUD + interactive 11-segment crimson progress scrubber + mutually exclusive bottom sheets, dynamic viewport PDF fit + Night dimmer veil, and foldable `≥640dp` 2-column spread with `44pt` center hinge gutter + 2-page stepping and dual-page dwell evidence.
- **Latest re-verification after design 12 polish (2026-12-27, commit `6895768`):** root `blood check` **ok**; shared client **67/67**; server **23/23**; Android core **51/51**; Web wasm build **ok**; `web_phone_shots.py` **PHONE SHOTS OK** (344×882–1440×900); `web_real_smoke.py` **WEB REAL SMOKE OK**; full offline gate **PASS=22 FAIL=0**; APK build **ok** (`0.2.100`/versionCode 1100); emulator install/launch and Home → Library → More → Back sanity passed without crash/FATAL/JNI errors. Polish details in [design 12 §Implementation status](12-professional-polish-plan.md#implementation-status-2026-12-27) and [design 13](13-screen-catalog.md).
- **Phase 1–4 verification at original revamp time (Blood v0.0.25; historical counts):**
  - `blood check` (root workspace) → **`ok: check`**
  - `packages/client` `model_tests.blood --engine vm` → **`66/66 passed`** (now 67/67)
  - `packages/android/run-tests.sh` (native Android core) → **`49/49 passed`** (now 51/51)
  - `blood test packages/server` → **`23/23 passed`**
  - `packages/web` `surface.wasm` build → **`ok: built`**
  - `python3 packages/web/scripts/web_phone_shots.py` → **`PHONE SHOTS OK`** (`344×882`, `360×740`, `390×844`, `712×840`, `1280×800`, `1440×900`)
  - `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 python3 packages/web/scripts/web_real_smoke.py` → **`WEB REAL SMOKE OK`**
  - Visual inspections confirmed crisp labels, centered icon buttons, un-occluded cover cards (`phone-real-library.png`), atmospheric Work Detail (`phone-real-work-detail.png`), foldable 2-pane split (`phone-712x840-work.png`), `344×882` Home (`phone-344x882-home.png`), and desktop Table + Inspector (`phone-1440x900-library-table.png`).
- **Environment note (historical):** at the original revamp-time check the Android APK build/emulator suites were not run in that shell; they were subsequently configured and run (see latest re-verification above and [DEVELOPMENT](../DEVELOPMENT.md)).
