# Redspine Design System (`DESIGN.md`)

**Source of truth:** [`packages/client/src/theme.blood`](packages/client/src/theme.blood), [`packages/client/src/icons.blood`](packages/client/src/icons.blood), [`packages/client/src/ui.blood`](packages/client/src/ui.blood), and [`packages/web/web/admin.css`](packages/web/web/admin.css).

Redspine is a **foldable-phone-first library manager and reader** (physical books, novels, light novels, manga, webtoons). Desktop prioritizes editing, organizing, and batch curation; phone and foldable screens prioritize fast reading resume, discovery, and low-friction capture.

---

## 1. Aesthetic & Palette (Obsidian & Crimson)

Dark-only shell designed to be **mostly dark, not pure black**. Warm obsidian charcoal layers provide separation with crisp `1px` hairlines instead of heavy drop shadows. **One intentional accent** (crimson) carries primary actions, active navigation/tab markers, selection rings, and reading progress bars.

*(The native Android reader keeps its separate Dark / OLED / Warm / Sepia / Paper reading themes.)*

### Surfaces & Borders
| Token (`theme.blood` / `admin.css`) | Hex / RGBA | Role |
|---|---|---|
| `BG_CANVAS` / `BG_VOID` / `--bg-0` | `#0f0f13` | Outer viewport canvas / root html background |
| `BG_BASE` / `--bg-1` | `#141419` | Main app background |
| `BG_TRAY` / `BG_RAIL` / `--bg-2` | `#1a1a21` | Sidebar, fold rail, bottom tab bar, floating trays |
| `BG_CARD` / `BG_SURFACE` / `--bg-3` | `#202028` | Primary content cards and sheets |
| `BG_RAISED` / `BG_ELEVATED` / `--bg-4` | `#292933` | Elevated controls, popovers, dialogs |
| `BG_HOVER` / `--bg-hover` | `#333340` | Hover state for raised surfaces |
| `BG_WASH` / `--bg-wash` | `#28141a` | Opaque crimson wash for selected/active surfaces |
| `BG_WASH_STRONG` / `--bg-wash-strong` | `#3b1721` | Stronger crimson wash for active chips, segments, switch tracks |
| `BG_WASH_HOVER` / `--bg-wash-hover` | `#4c1d2a` | Hover state for strong crimson wash surfaces |
| `LINE_FAINT` / `--line-faint` | `rgba(255,255,255,0.04)` | Ultra-subtle internal separators |
| `LINE` / `--line` | `rgba(255,255,255,0.07)` | Standard `1px` hairline borders and dividers |
| `LINE_STRONG` / `--line-strong` | `rgba(255,255,255,0.13)` | Focus/input/active borders |
| `LINE_ACCENT` / `--line-accent` | `rgba(234,68,84,0.42)` | Selected/inspected crimson border |
| `SCRIM` / `--scrim` | `rgba(0,0,0,0.62)` | Overlay sheet/dialog backdrop |
| `--scrim-card` | `rgba(26,26,33,0.88)` | Translucent floating status/pill surface |

### Ink & Semantic Accents
| Token | Hex | Role |
|---|---|---|
| `INK` / `--ink` | `#fdf8f3` | Primary titles, body text, high-emphasis icons |
| `INK_SOFT` / `--ink-soft` | `#ddd7d3` | Secondary text, active labels |
| `INK_MUTED` / `--ink-muted` | `#b9b4b1` | Metadata, authors, inactive tabs |
| `INK_FAINT` / `--ink-faint` | `#9c9693` | Captions, overlines, subtle placeholders |
| `ACCENT` / `--accent` | `#b82334` | Primary action fill (hover `#ca2b3d`, pressed `#9a1b2a`) |
| `ACCENT_MARK` / `--accent-mark` | `#ea4454` | Active nav/tab markers, spine marks, neutral progress |
| `ACCENT_TEXT` / `--accent-text` | `#f26b7a` | Crimson text on dark/wash surfaces (`5.38:1` on `BG_WASH_STRONG`, WCAG AA) |
| `FOCUS` / `--focus` | `#f26b7a` | Keyboard `focus-visible` ring (`2px` outline) |
| `SUCCESS` / `--success` | `#54cb92` | Completed/approved/connected states & success toast bar |
| `WARN` / `--warn` | `#eab056` | Queued/pending/review states & in-progress toast bar |
| `DANGER` / `--danger` | `#f2726b` | Errors, failed jobs, destructive confirm & error toast bar |

> **Contract:** Whenever a token changes in `theme.blood`, mirror the exact value in `admin.css` and verify all WCAG contrast assertions pass in `packages/client/src/model_tests.blood` without weakening thresholds.

---

## 2. Typography & Hierarchy

Warm serif establishes editorial/book identity; clean sans handles UI controls, metadata, and tables.

| Role (`theme.blood`) | Size | Face | Usage |
|---|---|---|---|
| `font_title()` | `28pt` | Serif Bold | Top-level screen titles |
| `font_metric()` | `27pt` | Serif Bold | Collection counts & overview numbers |
| `font_display()` | `22pt` | Serif Bold | Book Detail hero titles, brand wordmark (`-0.01em` tracking) |
| `font_heading()` | `17pt` | Serif Bold | Section headings (`Continue reading`, `Recently added`) |
| `font_subheading()` | `14pt` | Sans Semibold | Card titles, edition headings |
| `font_body()` | `13.5pt` | Sans Regular | Descriptions, synopsis, list copy |
| `font_control()` | `13pt` | Sans Semibold | Buttons, nav items, tabs |
| `font_label()` | `12.5pt` | Sans Medium | Field labels, chips, authors |
| `font_caption()` | `11.5pt` | Sans Regular | Secondary metadata, timestamps |
| `font_overline()` | `10.5pt` | Sans Semibold | Uppercase tracked section labels |
| `font_code()` | `12pt` | Mono | Identifiers, ISBNs, file metadata |

Rules:
- Use `font-variant-numeric: tabular-nums` on status readouts, counts, file metrics, and progress percentages.
- Allow **2-line wrapping** for book titles on cards (no aggressive 1-line truncation).
- Never duplicate a status word in body metadata when a status pill already renders right beside/below it.

---

## 3. Spacing, Radii & Breakpoints

### Spacing Scale (`4pt` grid)
`2 / 4 / 8 / 12 / 16 / 20 / 24 / 32 / 40pt`
- Phone gutter: `16pt` (`GUTTER_PHONE`)
- Desktop padding: `32pt` (`PADDING_DESKTOP`)

### Radii
- Control / button / input: `10pt` (`RADIUS_CONTROL`)
- Card / panel: `14pt` (`RADIUS_CARD`)
- Inner thumbnail / rule element: `8pt` (`RADIUS_INNER` / `RADIUS_COVER`)
- Floating toast / popover: `16pt` (`RADIUS_FLOATING`)
- Bottom sheet: `20pt` (`RADIUS_SHEET`)
- Pill / capsule badge: `999pt` (`RADIUS_BADGE`)

### Breakpoints & Shells
- **`< 640pt` (Foldable cover / phone):** Compact top bar + 4-tab bottom navigation (`Home`, `Library`, `Explore`, `More`). Minimum touch target **`44×44pt`** (`TOUCH_MIN`).
- **`640–979pt` (Foldable unfolded / tablet):** `72pt` left icon rail (`FOLD_RAIL_WIDTH`), two-column Home (`≥ 680pt`), Library split inspector, Book Detail two-pane split.
- **`≥ 980pt` (Desktop Web):** `240pt` sidebar (`SIDEBAR_WIDTH`), Grid/List/Table views, batch editing/curation, and persistent inspector (`≥ 1240pt`).

---

## 4. Component Patterns

- **Icons:** Single uniform stroke icon set in `packages/client/src/icons.blood` (`24×24` grid, `1.8pt` stroke, round caps, `2.7pt` dots), optically centered so glyphs stay crisp at `16–20pt`. No raw emojis as UI icons.
- **Elevation & Highlights:** Interactive controls use subtle `1px` hairline borders (`LINE`→`LINE_STRONG` on hover) and `ui_snap()`/`ui_swift()` transitions. Cover art uses restrained shadows (`14–18pt` blur, `5–6pt` dy) with subtle `rim_alpha` cloth highlights; floating sheets and notices pair deeper soft shadows with a `LINE_STRONG` rim instead of heavy drop shadows or red glows.
- **Book Cards (`ui_book_card`):** Flush `2:3` cover art (no padded double-frame border), subtle progress bar along the bottom edge when in progress, 2-line serif/sans title + author, single compact metadata pill, subdued `⋯` quick actions.
- **Interactive Status Cards:** Physical copy and Digital copy cards on Book Detail About tab jump directly to `Copies` (`WorkTab(2)`) and `Reading` (`WorkTab(1)`) on tap.
- **Filters Sheet:** Active filters always come first (Libraries → Shelves → non-empty Genres / Authors / Series → Copies → Rating → Sort). Empty facet sections are hidden. Creation (`New library or shelf`) lives below a hairline divider at the bottom.
- **Notice Toast (`ui_notice_rail`):** Compact floating pill/bar anchored bottom-right on desktop (`max_w: 380pt`) and above the bottom tab bar on phone. Countdown bar and icon always match semantic tone (`success`, `danger`, `warn`, `accent_mark` neutral). Hit targets stay `≥ 44pt` on phone / `36pt` on desktop.
- **Primary CTA Proportion:** Use crimson solid fill for **one primary action per screen**. Size desktop CTAs proportionally (`.Hug` with horizontal padding, e.g. `Resume reading` beside `Details`) rather than full-width slabs. On Web phone Book Detail without an active reader, keep `Manage copies` as outline/secondary.
- **Motion:** Fast, purposeful `120–200ms` transitions for state feedback (`ui_snap()`/`ui_swift()` in Blood, `140ms ease` in host CSS). Always honor `@media (prefers-reduced-motion: reduce)` (`animation: none !important` on `#status::before` and shortened/disabled transitions).

---

## 5. Anti-Patterns (Do Not Introduce)

1. **No nested cards-inside-cards.** Separate internal sections inside a card with whitespace and a single `1px` `LINE` hairline divider (`ui_rule`), never another bordered rounded rectangle.
2. **No raw emojis as UI icons.** Add missing glyphs to `packages/client/src/icons.blood`.
3. **No unprompted gradients, neon glows, or decorative looping animations.** Only cover-derived subtle tints and purposeful state transitions are allowed.
4. **No competing primary actions.** Secondary, utility, and destructive actions must stay visually quieter than the primary action and actual book content.
5. **No semantic color conflicts.** Never pair a green success icon with a crimson progress/timer bar.
6. **No dead facet headings or duplicate status text.** Hide empty filter groups and show each item's state once.
7. **No pure `#000000` shell backgrounds.** Keep the dark shell on the obsidian token ramp (`#0f0f13`–`#333340`).
