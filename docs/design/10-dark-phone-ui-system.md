# 10 — Dark and phone UI system

**Status:** Historical system specification — Phases A–D implemented and verified (2026-12-27); visual/token/component details are superseded by [design 11](11-visual-revamp-obsidian-crimson.md), [design 12](12-professional-polish-plan.md) and [design 13](13-screen-catalog.md)  
**Decision owner:** Redspine maintainer (2026-12-26)  
**Related:** [design 09 — shared Web/Android client parity](09-shared-client-parity.md), [research 14 — Blood UI patterns on GitHub](../research/14-blood-ui-patterns-2026-12-26.md), [research 12 — Blood UI design survey](../research/12-blood-ui-design-survey-2026-12-25.md)

**Implementation progress (2026-12-27):** Phases A–D are implemented in the shared client and hosts (see M39/M40) —
`theme.blood` tokens + contrast tests, tokenized style helpers and cover-fallback-only colour
literals, dark CSS custom properties, shared stroke icons (`icons.blood` + Web stroke/triangle
painter, CSS mask removal), the shared notice queue/rail with timed countdown, +N queue and real
Undo actions, shared overlay sheets (delete/revoke/filter/work actions/quick actions/More menu)
with safe areas and Back handling, shared empty states and copy pass, work-detail tabs with sticky
phone action bar and top bar, phone catalog filter sheet + active filter count + sidebar
expand/collapse, catalog card quick-actions sheet, motion fade/rise styles on overlays/notices
with reduced-motion paths on both hosts, dashboard stat cards/readouts/reading activity bars, and
extended Web/Android QA evidence captures.

**Superseding polish decisions (2026-12-27, design 11/12/13):** the phone shell is now the
**four-tab** bar **Home · Library · Explore · More** (Imports and Activity live inside the More
sheet; no fifth Shelves tab). Work Detail tabs are **About · Reading · Copies · Metadata**.
Radii tokens are control 10 / card 14 / inner 8 / floating 16 / sheet 20 / cover 8. Breakpoints
are <640 phone, 640–979 fold rail (72pt), ≥980 desktop sidebar (240pt), with compact <820 and
narrow <460. The command palette (Cmd/Ctrl+K) and Web workbench were added later in design 11;
light/paper themes remain out of scope. See [design 13](13-screen-catalog.md) for the current
screen/interaction contract.

## 1. Purpose and scope

This document turns the UI findings in research 14 into a concrete design system for Redspine's
shared Web/Android management UI (`packages/client`) and the phone-facing Android chrome. It
covers the dark experience now and designs every screen from a **390 × 844 pt phone** outward.

**In scope**

- Dark colour, surface and typography tokens with measured contrast.
- Phone-first layout, navigation, bottom sheets and safe-area/inset behavior.
- Component rules for buttons, fields, chips, cards, notices/Undo, modal dialogs and empty states.
- A shared vector icon system for Web and Android.
- Motion tokens with reduced-motion behavior.
- Work detail tabs/sticky actions, catalog/filter phone flows, dashboard readouts.
- Accessibility requirements, copy/vocabulary rules, implementation phases and verification.

**Explicitly out of scope for this doc**

- **Themes:** light/paper modes, OS colour-scheme following, and user-selectable palettes. The
  shared UI stays dark; the native Android reader keeps its five reading themes (Dark / Sepia / Paper / OLED / Warm). A shared light/paper theme is deferred (research 14 §3.1).
- **Keyboard UX:** command palette, shortcut sheets, global shortcuts, keyboard selection/grid
  navigation, and help overlays. *Later update:* the `Cmd/Ctrl+K` command palette (query/real work
  matches/go-to actions/desktop Grid-Table switch) shipped in the design 11 follow-up; shortcut
  sheets, extra global shortcuts and keyboard grid navigation remain out of scope. Focus-visible
  ring styling remains part of accessibility regardless of input device.
- New reader features, upload/download native bridges and reader handoff beyond their entry-point
  placement (owned by design 09 Phases 3–4).

### 1.1 Principles

1. **Dark, warm, quiet.** Keep the existing oxblood/cream library identity: warm charcoal tiers,
   cream ink, one wine-red signal. Book covers supply the colour.
2. **Phone first.** Every screen works one-handed at 390 × 844; desktop is the same information
   with more horizontal room, not a separate design.
3. **One accent.** Wine red marks the primary action and current selection only. Status meaning
   always uses an icon or word in addition to colour.
4. **Flat tiers, hairline edges.** Tiers separate surfaces; no glow, blur or gradient behind text
   or controls. Depth is one flat step plus a 1px edge; shadow only under floating surfaces.
5. **Measured, not vague.** Show real counts and state with tabular numerals; say what a number
   means; destructive actions say what will happen.
6. **Short, interruptible motion.** 120–280 ms utility motion, no looping decoration, reduced
   motion snaps geometry.
7. **Shared behavior, native finish.** Web and Android share screens and patterns; each host adds
   its platform insets, Back behavior, haptics and touch feel.

---

## 2. Tokens (historical dark palette; current theme is Obsidian & Crimson)

> **Supersession note:** the palette below is the original Phase A dark token set. The current palette and semantic helpers live in `packages/client/src/theme.blood` and are documented in [design 11 §4](11-visual-revamp-obsidian-crimson.md) and [design 13 §8](13-screen-catalog.md); theme.blood + contrast tests are the source of truth. Keep this table as design history only.

Tokens live in one shared Blood module (`packages/client/src/theme.blood`) and are mirrored as
CSS custom properties in `packages/web/web/admin.css` for host chrome. Screens consume semantic
tokens only; no new raw colour literals in `ui.blood`.

### 2.1 Colour tokens

| Token | Value | Role | Notes |
|---|---|---|---|
| `bg.canvas` | `#0a0709` | Fields/wells, deepest recess | Existing `--bg-0` |
| `bg.base` | `#0e0a0c` | Window and main content ground | Existing `--bg-1` |
| `bg.tray` | `#120d10` | Sidebar, inset panels, pressed state | Existing `--bg-2` |
| `bg.card` | `#181216` | Cards, panels, list rows | Existing `--bg-3` |
| `bg.raised` | `#21181e` | Secondary keys, floating surfaces, sheets, notices | Existing `--bg-4` |
| `bg.hover` | `#2e2228` | Hover wash on raised/card controls | Existing hover value |
| `bg.wash` | `#2a141b` | Active navigation row, selected segment | Wine wash |
| `bg.wash-strong` | `#401824` | Selected filter/toggle chip | Use with accent border |
| `line` | `rgba(242,228,224,0.08)` | Default 1px hairline | Existing |
| `line.strong` | `rgba(242,228,224,0.14)` | Hover/emphasis hairline, card edge | Existing |
| `line.accent` | `rgba(194,59,78,0.55)` | Selected chip/card edge | Non-text, 3:1+ |
| `ink` | `#f2eae2` | Primary text and icons | Existing |
| `ink.soft` | `#d2c5c8` | Body text on cards/panels | Existing |
| `ink.muted` | `#b0a1a5` | Secondary text, metadata | Existing |
| `ink.faint` | `#96878b` | Captions, hints, placeholders | **Minimum faint token**; remove `#84767a` |
| `accent` | `#9f2b3c` | Primary action fill | Text `ink` on it = 6.12:1 |
| `accent.hover` | `#b33447` | Primary action hover | Text 5.04:1 |
| `accent.pressed` | `#882232` | Primary action pressed | Text 7.60:1 |
| `accent.mark` | `#c23b4e` | Non-text marks: progress bar, nav marker, selection border | >=3.54:1 on card; never body text |
| `focus` | `#e36b7c` | Focus-visible ring | 2px ring, 2px offset |
| `danger` | `#f07167` | Error text/icons, destructive emphasis | Use with icon/word |
| `success` | `#6bc28f` | Fine/connected/completed states | Use with icon/word |
| `warn` | `#dfad5e` | Warnings, retry/pending states | Use with icon/word |
| `scrim` | `rgba(0,0,0,0.56)` | Modal/sheet backdrop | One translucent layer |

**Status washes (composites over `bg.card`):** danger/success/warn at 14% for badge/alert
backgrounds; neutral wash white 8%. Always pair with the status icon and label.

**Contrast contract (measured):**

| Pair | Ratio | Use |
|---|---:|---|
| `ink` on `bg.card` / `bg.base` | 15.52 / 16.53 | Text >=4.5 |
| `ink.soft` on `bg.card` | 11.05 | Body text |
| `ink.muted` on `bg.card` / `bg.base` | 7.46 / 7.95 | Secondary text |
| `ink.faint` on `bg.card` / `bg.base` / `bg.raised` | 5.40 / 5.75 / 5.05 | Captions/hints |
| `danger` on `bg.card` | 6.39 | Error text |
| `success` on `bg.card` | 8.57 | Success text |
| `warn` on `bg.card` | 9.04 | Warning text |
| `ink` on `accent` / `accent.hover` | 6.12 / 5.04 | Primary button |
| `accent.mark` on `bg.card` | 3.54 | Non-text only (>=3:1) |

Rules:

- No raw hex/rgba in screen code after migration; use tokens.
- **One accent rule:** `accent*` is only for primary action, current selection, progress/focus
  marks. Never use accent for persistent status ("synced"), body text, badges or decorative
  chips. Errors are `danger` (coral), not accent wine, and always carry an icon/word.
- No gradients, glows or blur over text/form controls. Cover fallback gradients are content
  placeholders, not chrome. Shadows only on covers and floating surfaces (sheet, modal, notice).
- Styling helpers (`ui_field_style`, `ui_primary_style`, `ui_card_style`, `ui_panel_style`,
  `ui_inner_style`, `ui_rule`, badge/chip styles, nav styles) become the only place tokens are
  assembled.

### 2.2 Typography

Use `ui.Font` faces and explicit point sizes for new/updated styles. Keep the serif display face
for library/work titles; never for controls or body copy.

| Role | Size (pt) min → desktop | Face | Use |
|---|---|---|---|
| Display/title | 22 → 28 | Serif bold | Screen title, work title |
| Section heading | 17 → 18 | Serif bold | Panel/section titles |
| Subheading | 14 | Sans semibold | Card/field group titles |
| Body | 13.5 | Sans regular | Descriptions, paragraphs |
| Control/label | 12.5–13 | Sans medium/semibold | Buttons, fields, nav labels |
| Caption/meta | 11.5 | Sans regular | Authors, timestamps, helper text |
| Overline | 10.5 | Sans semibold, wide/caps | Section eyebrows, counts |
| Metric | 24–30 | Sans bold, **tabular** | Stat numbers, page counts, sizes |
| Code/ID | 12 | Mono | ISBN, pairing code, URLs, JSON, IDs |

Rules: use `ui.FACE_TABULAR_MONO` (or right-aligned fixed-width measurement) for every changing
number/stat/ratio; use `text_align: Right` for numeric columns; minimum caption size 11.5pt on
phone; no text under 10.5pt; avoid truncating titles without an accessible full value (`description`
or detail view); sentence case for controls; overlines only for section grouping.

### 2.3 Spacing, radii and measures

- **4pt grid:** `2, 4, 8, 12, 16, 20, 24, 32, 40`; gaps 8/12/16, panel padding 14–18, phone screen
  gutter 16, desktop content padding 32 (tablet 20).
- **Radii:** controls/fields 10; cards/panels 14; inner rows 8; raised floating 16; phone bottom
  sheet / large overlays 20; covers 8; pills only badges/status (999); circle only avatars/dots.
  Concentric rule: an inner radius stays one step inside its parent radius (card 14 with 6 padding
  holds rows at 8).
- **Borders:** 1pt hairline, never thicker except focus/selected emphasis (selected chips 1pt
  accent border + wash, selected cards 1pt `line.accent`).
- **Control heights:** phone/touch visual 44pt (minimum hit box 44×44); desktop visual 36pt;
  fields 44pt phone / 38pt desktop; nav items 44pt phone; chips 36pt visual with 44pt hit row.
- **Layout:** desktop sidebar 240pt; fold rail 72pt; content max width unconstrained for grids,
  720–760pt for reading/forms; phone single column, full width minus 12–16pt gutters.

### 2.4 States

| State | Treatment |
|---|---|
| Rest | Flat fill from token, 1pt hairline where on a surface |
| Hover (pointer only) | `bg.hover` or lightened border; never reveals required actions |
| Pressed | `bg.pressed` / `accent.pressed`, optional 4% opacity/scale press feedback |
| Focus-visible | 2pt `focus` ring, 2pt offset; never shown for pointer presses |
| Disabled | 40% opacity, no hover/press, same layout |
| Selected | Wash background + accent border + bold word or check icon; also marked in semantics |
| Loading | Disabled + label suffix "…" or inline progress; keep layout size stable |
| Error | `danger` border/text + status icon + message directly beneath the field/control |

---

## 3. Motion

Motion uses the pinned toolkit's `ui.motion` tokens and `v.spring` / `Style.fade_enter` /
`Style.fade_exit` where supported by both hosts. Keep the existing host scroll/momentum behavior;
motion must never block input.

| Interaction | Token / duration | Notes |
|---|---|---|
| Selection highlight movement | `ui.motion.LEAD` / `TRAIL` (150/220 ms, no bounce) | Highlight drawn under rows/cards; no overshoot |
| Press feedback | 100 ms, 4% travel or pressed fill | Result/action fires immediately |
| Screen/card/panel mount | `ui.motion.SETTLE` or `fade_enter` 160–200 ms + 6pt rise | No layout shift; cuts under reduced motion |
| Bottom sheet (phone) | `ui.motion.GLIDE` 280 ms enter / 230 ms exit | Scrim fades 160 ms; content does not bounce |
| Notice rail | 120 ms fade + 4pt rise | Fades out in place; countdown bar linear |
| Cover image load | 200 ms opacity fade | Existing Web fade kept; Android equivalent |
| Dialog/modal | `SWIFT` 200 ms scale 0.98→1 + scrim fade | 160 ms exit |

Rules:

1. **Result first.** State changes and input take effect before motion; no key/tap waits for an
   animation.
2. **One goal per spring.** New target keeps position/velocity; never restarts or queues.
3. **Reduced motion = one step.** Web already passes `prefers-reduced-motion` to the surface;
   Android passes `reduce_motion` in `abi.blood` to `.Reduced`. Geometry/travel/scale become
   cuts; short fades may remain. Verify every new motion in both states.
4. **Rest costs nothing.** No looping pulses/glows; progress bars update from data, not decoration.
5. **No frame-moving layout.** Sheets/notices float; they never push content.
6. On Android, feedback uses the same press/selection rules; haptics only for direct actions
   (shelf toggle, selection confirm if adopted) and respect system settings.

---

## 4. Component specifications

### 4.1 Buttons and action rows

- **Primary:** one per view (Add a book, Save, Approve, Confirm delete). Fill `accent`, text `ink`,
  radius 10 (`RADIUS_CONTROL`), 44pt phone / 36pt desktop. Disabled 40%.
- **Secondary:** `bg.raised`, `line` border, text `ink.soft`; 44pt phone.
- **Ghost/text:** transparent, `ink.muted` → `ink` hover; used for Back, Cancel, row links; still
  44pt hit box on phone.
- **Danger:** outlined/tinted `danger` for destructive confirmation; never the same red fill as
  primary — delete confirmation uses danger emphasis, not wine-accent primary.
- **Action tiles (dashboard quick actions):** rows/cards with 18–20pt icon + label; 2-column
  grid on phone; primary "Add a book" alone on its row or first tile; no ignored icon slots.
- Every button reserves its icon width (18pt + 8pt gap) only when it renders an icon; remove the
  current 38pt blank left padding when no icon exists.

### 4.2 Fields and forms

- Field: `bg.canvas`, 1pt `line` border (hover `line.strong`, focus `focus` ring), radius 10,
  pad `12 × 12`, 44pt tall on phone / 38pt desktop, text `ink`, placeholder `ink.faint`.
- Labels above fields, 12.5pt medium, gap 6; optional hint beneath label or field in
  `ink.faint`; never placeholder-only labels.
- Validation error directly under the field in `danger` with a small alert glyph; keep value.
- Multi-field phone forms stack vertically; two-column only when each column stays >=150pt.
- Numeric fields use tabular input styling; ISBN/URL/pairing code use mono.
- Search: full-width field with leading search glyph; clear action when text exists; keyboard/focus
  behavior unchanged (out of scope), but field must scroll above IME.

### 4.3 Chips, toggles and segmented controls

- **Filter/chip:** idle `bg.raised`, `line`, radius 10, label `ink.soft`; selected
  `bg.wash-strong` + 1pt `line.accent` + 13pt semibold + leading check glyph. Selected state is
  marked in accessibility flags (`aria-pressed`/selected), not colour alone.
- **Toggle-style buttons** ("Files only", grid/list, auto-approve): render with the toolkit's
  toggle/selected semantics; include a visible persistent indicator (check glyph or accent edge)
  plus the label; never wash alone.
- **Segmented control** (reader flow, mobile view switch): outer well `bg.canvas` radius 10,
  pad 3; selected cell raised with hairline; each cell 44pt hit on phone; text 12.5pt medium.
- Chip rows wrap; on phone horizontal scroll rows are acceptable for sort/filter summaries with
  44pt tall hit area; never hide the active filter summary.

### 4.4 Cards, book cards and list rows

- **Panel/card:** `bg.card`, radius 14, 1pt `line`, pad 14 phone / 18 desktop, gap 12.
- **Book card (grid):** cover sized by available width; cover radius 8 with
  subtle shadow; title 14pt semibold (2 lines max), author 11.5pt `ink.muted`, format/status row
  with status word + icon when space allows. Card padding 6; hover only decorative.
  **Quick actions on phone:** visible overflow button (⋮, 44pt hit) at card top-right or long-press
  opens a bottom action sheet (Open, Read/Continue on Android, Add/Remove shelf, Edit, Download
  later). Never require hover to reveal an action.
- **Book row (list):** height >= 72pt; cover thumb 48×72; title/author; metadata on right with
  one primary state; full row tappable.
- **Selected state** (where selection exists): 1pt `line.accent` ring in reserved padding/gap so
  applying it never shifts layout; use `bg.wash` tint only on selected segment/nav, not whole
  card fill.
- **Stat card:** label overline `ink.muted`, large tabular number `ink`, caption 11.5pt; phone
  2×2 grid, equal heights; no gradients behind numbers.
- **Empty/illustration shelf spines:** existing decorative shelf/cover motifs stay subtle; one
  per empty panel maximum.

### 4.5 Notices, toasts and Undo

Replace the scattered `*_notice` / `*_error` fields with one model notice queue and one shared
rail.

**Model shape (design):**

```text
Notice {
  kind: Done | Problem | Task
  text: str                  # one short sentence, states what changed
  severity: info | warn | error   # glyph/tone only; not colour-only
  action: Option<Msg>        # usually Undo / Retry / View
  action_label: str          # "Undo", "Retry", "Open"
  expires_ms: u64            # 4000 plain, 5000 undo, 6000 problem, 0 = held while task active
  created_seq: u64
}
Model.notice: Option<Notice>  # one visible; Model.notice_queue: Vec<Notice> (# +N waiting)
```

Rules:

- **One visible notice at a time.** A newer notice of the same kind replaces; a notice with an
  active Undo is not displaced by background/other kinds until it expires. Queue shows `+N`
  count when more wait. Field-level validation errors stay inline at the field, never in the rail.
- **Placement:** desktop: bottom-left of the content area (not over the sidebar or right edge);
  phone: bottom above local nav/action bar with safe-area padding, max-width
  `calc(100% - 32pt)`. Floating `bg.raised`, 1pt `line.strong` or status hairline, radius 16,
  shadow; never shifts layout.
- **Content:** one sentence + optional single action button (Undo/Retry) + optional dismiss ×;
  severity glyph in `danger`/`warn`/`success` or `ink.muted`. Countdown bar 2pt along the
  bottom edge only when the notice auto-expires; pauses on hover/focus/press.
- **Timings:** plain done 4s; Undo 5s; problem 6s; task/"running" held until replaced with final
  result; repeated same notices coalesce; announce politely except errors (assertive).
- **Undo policy (verify server capability first; never promise fake Undo):**

| Action | Pattern |
|---|---|
| Shelf/library membership toggle, metadata lock toggle, mark read/finished | Apply + notice with Undo (inverse request) |
| Reject import, cancel/retry job, revoke device, delete book | Confirm modal with consequence copy; no Undo if API cannot restore; revoke/delete explain irreversibility |
| Cover replace/remove, metadata field apply | Undo only if server keeps previous asset/claim; otherwise confirm or Done toast |
| Create library/shelf | Done notice; if delete-truly-empty, offer Undo where safe |

- All engine actions route: success → Done notice (with Undo if reversible); recoverable failure →
  Problem notice with Retry; blocking load failure → inline state with Retry button in the panel.
- Migrate screen-by-screen; remove old notice rendering as each screen moves.

### 4.6 Modal dialogs and bottom sheets

One shared overlay building block with two presentations:

- **Desktop modal:** centered card 420–480pt wide, `bg.raised` (or `bg.card` with `line.strong`),
  radius 16, pad 20, `scrim` backdrop, shadow. Title 17pt semibold, body 13.5pt `ink.soft`,
  actions right-aligned (Cancel secondary, confirm danger/primary).
- **Phone bottom sheet:** full-width panel anchored bottom, top radius 20, `bg.raised`, grabber
  bar 36×4pt `line.strong`, header with title + close (44pt hit), scrollable body with
  `max_h: 85% viewport`, sticky footer actions, bottom padding safe-area + 16pt. Slides with
  `ui.motion.GLIDE`; scrim fades. Drag-to-dismiss is optional; tap-scrim and Back close.
- **Behavior:** implemented with `overlay: true, blocks_input: true`; focus trapped inside;
  initial focus on the safe action in destructive dialogs; focus returns to trigger on close;
  Back/escape closes only the topmost sheet; underlying screen never scrolls.
- **Uses:**
  - Delete book / revoke device / unpair: confirm dialog or phone sheet with explicit consequence
    copy and danger button; replaces inline delete confirmation at the bottom of work detail.
  - Phone filters: filter bottom sheet with live application, sticky footer "Clear all" +
    "Show N books".
  - Phone quick actions: card/row overflow action sheet.
  - Phone forms/metadata pick/edit: sheet or pushed screen with Back, Save/Cancel sticky footer.
  - Device pairing QR/code details and app update prompt on phone: sheet.
- **Not modals:** long static content (work detail, settings sections) stays as screens; do not
  nest scrollable sheets in sheets more than one level.

### 4.7 Icons

- **Set:** stroke glyphs on a 24×24pt grid, 1.8pt stroke, round caps/joins, 18pt default size
  (16pt compact, 20–24pt nav/empty). Required initial set: `home, library, imports, activity,
  devices, options, add, upload, search, refresh, back, chevron-right, chevron-down, close,
  check, alert, info, trash, edit, more, shelf, read/book, bookmark, download, external`.
- **Implementation:** add `packages/client/src/icons.blood` drawing with `ui.canvas_static`
  (Cradle `icons.blood` pattern), cached per glyph. Extend `packages/web/web/render.js` to paint
  the stroke/tri/icon planes already pulled by `window.js` (Android's Vulkan host already paints
  them); alternatively ship matching PNG/SVG icon assets through the existing image path if the
  Web painter slips. Remove the CSS mask iconography block from `admin.css`; icons must render
  identically in shared Web and Android screens.
- **Rules:** every icon button has an explicit accessible name; icons never stand alone for
  navigation or status without a label (bottom nav shows icon + label; status badges show icon +
  word). Active nav icon uses `ink` + 3pt `accent.mark` marker; inactive uses `ink.muted`.
- Keep existing app logo / cover fallback monograms; do not replace book covers with icons.

### 4.8 Empty, loading and error states

- **Empty state:** one shared component: optional small shelf/spine motif, 15pt semibold title
  (what is empty), 12.5pt `ink.muted` one-sentence explanation of how to fill it, primary action
  button (and secondary link only if useful). Examples:
  - Imports empty: "No staged imports yet" / "Upload an EPUB or PDF and it will wait here for
    review." + **Upload file**.
  - Jobs empty: "No activity yet" / "Metadata refreshes, cover fetches and imports appear here
    with their status." + **View library**.
  - Devices empty: "No readers paired" / "Create a pairing code above and enter it in Redspine
    Reader on Android." (button Create pairing code if not in view / focus).
  - Acquisition empty: "No requests yet" / "Ask for a title and Redspine searches the configured
    channel." + focus Request form / clear action.
  - Search no matches: "No matches" / "Try a shorter title or clear the active filters." +
    **Clear search** / **Clear filters**.
  - Metadata no claims: "No suggestions yet" / "Run a lookup to fetch fields from enabled
    providers." + **Look up metadata**.
- **Loading:** first load shows a quiet skeleton (2–3 card/line blocks, `bg.card` with 0.6
  opacity pulse removed under reduced motion) or a single quiet "Loading…" line in the panel;
  refresh keeps current content visible and adds a small inline activity line/indicator. Never
  replace the whole screen with bare text if content is present.
- **Errors:** inline within the affected panel with status glyph, plain message and **Retry**
  button; transport errors that block nothing use the notice rail. Keep field errors at fields.
- **Measured readouts:** job/import rows show state badge + attempt count when >1, bytes/size
  when known, last error trimmed with expand/detail; sync shows last sync time/count; never
  just "Synced OK".

---

## 5. Phone-first layout and navigation

### 5.1 Breakpoints

| Range | Name | Shell |
|---|---|---|
| <640pt | Phone | Top app bar (except Book Detail), single column, 4-tab bottom nav, bottom sheets |
| 640–979pt | Foldable/tablet | 72pt left rail; two-column Home >=680; Library split inspector; 2–4 column grids |
| >=980pt | Desktop | Fixed 240pt sidebar + content column; table/inspector workbench on Web |

Use the shared `v.width()` breakpoints in `ui.blood`: `is_phone < 640`, `is_fold_rail 640–979`,
`is_desktop >= 980`, `compact < 820`, `narrow < 460`; see [design 13 §1](13-screen-catalog.md#1-shells-breakpoints-and-layout-rules).
Phone design target: **390 × 844 pt**, test also 360 × 740, 344 × 882 and 712 × 840 fold.

### 5.2 Phone shell

- **Top app bar (48–56pt + top safe inset):** current phone top bar is brand logo + `Redspine`, Refresh icon button and primary `+` Add button (44pt hits) on all screens except Book Detail; Library carries its own scroll header with title/count/Grid-List. There is no persistent sync/connection status pill in the current UI (errors appear inline on the affected panel). Book Detail uses its own Back (44pt) + short title + ⋯ More top bar.
- **Bottom navigation (56pt + bottom safe inset):** four tabs:
  **Home, Library, Explore, More**. Each tab: 20pt icon above 11pt label, 44pt
  minimum hit, active = icon + label `ink` + `bg.wash` pill/band + crimson marker;
  inactive = `ink.muted`. **More** opens a bottom sheet listing Request a book (when enabled),
  Imports, Activity, Devices, Options, Account/Sign out; it is not a new screen. All routes
  remain reachable.
- **Bottom nav visibility:** Book Detail hides bottom nav and uses a back top bar plus a contextual sticky bottom action bar on Android app shell (Read/Continue), when requesting a missing ebook, or while editing (Cancel/Save); it is hidden on Web when no action applies. Imports/Activity/Devices/Options remain shared screens with bottom nav; their review/edit forms are inline panels.
- **Content:** single column, 16pt side gutters, 12–16pt vertical gaps, scrollable content
  between app bar and nav/action bar. Never place an inline expanded form above a grid on phone
  without scrolling into view; open filters/add flows as sheets or pushed screens.
- **Status/connection:** current shared UI surfaces request/sync failures inline in the panel that owns them (plus operation notices), rather than a persistent app-bar connectivity pill; a global connectivity pill remains a future enhancement.

### 5.3 Screen-by-screen phone structure

| Screen | Phone structure |
|---|---|
| **Setup / Login / Boot** | Single column card, brand at top, max width 430, 44pt fields/button; no hero side panel below 920 already; keep helper text and error inline; safe-area padding |
| **Home / Dashboard** | Greeting (app shell falls back to `Your library`) + library name; Continue reading block first (real cards or calm empty state + Browse library); quick format chips (All books / Physical / E-books); phone summary strip Books/Reading/Finished/Shelves; Recently added grid + View all books; reading activity when present. On `vw >= 680` two-column layout adds Collection Overview + Shelves & Libraries rail; desktop Web adds Server & Curation actions. No Up Next/streak |
| **Library / Catalog** | Phone scroll stream: compact Library title + count + Grid/List; search field + Search button; Filters (active count) / Sort / Physical / Request row; All/Books/Novels/Manga/Webtoons strip; active chips; additions open inline Add panel; Filters opens bottom sheet (Files only lives there). Grid 2 columns on phone; fold grid splits with 240pt inspector; desktop Web adds List/Table, selection and optional >=1360 inspector |
| **Work detail** | Pushed screen: Back top bar + ⋯ More menu (Request ebook when enabled, Edit book, Refresh, Delete). Hero (cover, title, subtitle, authors, chips) then **tabs**: About / Reading / Copies / Metadata. About shows Physical/Digital status cards, Manage copies/Reading details and synopsis/shelves. Sticky bottom action bar appears on Android Read/Continue, when requesting a missing ebook, or while editing (Cancel/Save); it is hidden on Web when no action applies |
| **Imports** | Upload panel (Upload file, auto-approve toggle, progress/Cancel on Android), staged imports list, and inline Import review below (metadata edit, approve new/existing, reject). Request panel/sheet handles acquisition; review is not a separate pushed screen |
| **Activity (Jobs)** | Single column cards: kind, state badge, progress/attempts, error expandable, Cancel/Retry actions 44pt; empty state with guidance; refresh shows quiet inline status |
| **Devices** | Pair a reader panel first: Create pairing code, code card (mono), server URL, hint/expiry; reading sync log summary + Compact sync log; paired device cards with platform/last seen/status + Revoke (confirm sheet). Compact sync executes directly; Devices is also reached from More |
| **Options** | Sections as cards: Android app options panel (app shell: reader appearance, update check/open download, Unpair) above server panels; Server version; Book requests (IRC) with Edit settings; Metadata providers; Account/Sign out on phone. Fields stack on narrow widths |
| **Add book / Metadata lookup** | Inline Library Add panel (`Add a book` / phone `+`): metadata lookup (title, author, ISBN) → result cards with `Use result`, manual fields, add/save button; fields stack on narrow widths; loading/empty guidance |

### 5.4 Fixing sidebar and filters

- **Desktop sidebar:** keep current grouping; make **+N more libraries/shelves** a real
  expand/collapse control (44pt hit) rather than dead hint text; keep counts; active library
  expands its shelves; optionally add Authors/Series/Genres counts as secondary sections once
  data exists.
- **Phone filters bottom sheet:** sections Libraries, Shelves, Authors, Series, Genres, Minimum
  rating, Files only; each chip 44pt hit, selected check + accent border; changes apply live or on
  "Show N books" sticky footer; header has Clear all + Close; active count updates.
- **Active filters row:** shows removable chips for every active filter/sort/library/shelf with
  ×; "Clear all" ghost action; tapping opens filter sheet at the right section.
- Labels: choose **Activity** everywhere in navigation/accessibility metadata for the jobs
  screen; section heading "Background jobs" can remain inside the Activity screen. Remove
  `Jobs`/`Activity` mismatch in icon/label/aria.

### 5.5 Dashboard readouts and chart

- **Stat row:** phone summary strip shows real Books / Reading / Finished / Shelves; two-column Home uses the Collection Overview 2×2 tiles using the same real counts; desktop adds real Server & Curation actions. Use existing overview/works/facets data; do not invent metrics or `up next`.
- **Readout strip (second row or inside hero):** available facts only: formats split
  (EPUB/PDF/Print), shelves count, annotations count, storage/assets count if present, last sync
  age. Use tabular numerals and explicit labels; source/trust line in 11.5pt `ink.faint`
  ("Counts from your Redspine server").
- **Reading activity chart:** simple flat bar chart (7-day or 12-week) built from reading
  progress/events the model actually receives; bars use `accent.mark` at 100% height over a 0.6
  opacity track, labels in `ink.muted`, tabular axis numbers, max 7 bars on phone, 12 on desktop;
  empty state "No reading activity yet" with hint to open a book on Android Reader. Optionally use
  the `hemocharts` `ui.View` adapter later; initial implementation can draw rects with existing
  `ui` primitives (no new dependency required).
- **Activity/jobs readout:** show running/failed counts and latest attempt info; tap opens
  Activity screen.

---

## 6. Accessibility and platform requirements

### 6.1 Touch targets and touch behavior

- Every interactive element on phone has a **44 × 44 pt** minimum hit box: shared buttons,
  fields, chips, nav tabs, sheet rows/actions, overflow buttons, back/close, delete/undo actions,
  segmented cells, native reader chrome/segments (currently 28–32pt for some segments — enlarge
  visual height or wrap hit box to 44pt).
- Spacing between adjacent targets >= 8pt. Inputs use 16pt text minimum on phone to avoid browser
  zoom; form scrolls above IME.
- No hover-only actions: quick actions, delete, revoke, shelf membership, row secondary actions
  all reachable by tap/overflow/long-press. Hover states remain decorative on pointer devices.
- Press feedback on phone: subtle pressed fill/opacity or scale 0.98–0.99; no delayed action.

### 6.2 Safe areas and insets

- **Web:** `index.html` already uses `viewport-fit=cover`; add `env(safe-area-inset-top/
  bottom/left/right)` to the host shell, bottom nav, sheets and notices; phone layout reads the
  available height and avoids the home indicator/notch.
- **Android:** targetSdk 35 is edge-to-edge. Add JNI WindowInsets acquisition (status bars, nav
  bar, display cutout, IME) and feed insets into both shared screens and native screens instead
  of hardcoded 36–38pt top padding. Shared layout uses top inset for app bar, bottom inset for
  nav/bottom action bars, bottom+IME for sheets/forms; native reader/display panels get the same
  values. Verify with emulator gesture nav and 3-button nav.

### 6.3 Screen readers and semantics

- Wire the Web host's existing polite/assertive live regions and `announcer` to notice changes,
  screen changes and blocking errors (polite for Done, assertive for Problem/error; identical
  text is replaced with a clear+set so it re-announces). Android links the shared UI's semantics
  to TalkBack where the adapter exposes it; keep native reader semantics intact.
- Use real roles/states: buttons pressed/selected for chips/files-only/view toggle/segments;
  dialog role + modal flag for overlays/sheets; labels for fields; alt/description for covers
  ("Cover of {title} by {author}"); headings/sections named; status text announced.
- Pass explicit accessible names for icon-only controls (more, back, close, remove chip); stop
  discarding the `aria` argument in helpers.
- Focus returns to the trigger when a sheet closes; destructive modal focuses cancel/safe action.

### 6.4 Contrast and text

- All text >=4.5:1 on its actual surface; icons/borders/focus >=3:1. Add a Blood-side
  `contrast(a, b)` helper and a model test that checks every token pair in §2.1 and every new
  badge/wash composite; fail the test on regressions.
- Minimum text size 11.5pt on phone (10.5pt only for overlines); avoid horizontal truncation of
  important labels; wrap controls rather than clipping; verify layout at 200% system text/zoom
  and 320pt width.
- Never encode state with colour alone: pair with icon/word/check/bold as specified.

---

## 7. Copy and vocabulary

Keep one word per idea across screens, docs, notifications and accessibility labels.

| Concept | Use | Avoid |
|---|---|---|
| Catalog object / user-facing book | **Book** (Work in API/domain docs) | Title/Work/Item mixed in UI |
| Physical or digital copy | **Copy** | Instance/Item |
| File or cover binary | **Asset** | File when it means asset |
| Staged upload awaiting review | **Import** | Upload/Job mixed |
| Background operation | **Activity** screen; **Background jobs** section heading | Jobs as nav label/aria inconsistency |
| Curated grouping | **Library** (top-level), **Shelf** (user collection, maps to Collection in API) | Group/Collection/Tag mixed |
| User request to acquire | **Request** | Acquisition in UI copy |
| Metadata claim | **Suggestion** or **Claim** with provider name | Metadata blob |
| Reading device | **Reader** / **Device** | Client/Tablet |
| Signed-in user | **Account** | Profile/User mixed |

Rules:

- Actions are verbs ("Add a book", "Upload a file", "Create pairing code", "Save changes");
  states are adjectives ("Connected", "Failed", "Unread", "Read").
- Destructive confirm sheets state the consequence in one sentence and whether it can be undone
  ("Delete this book and its editions, copies and assets? This cannot be undone.").
- Notices say what changed, not just "Done": "Cover removed · Undo", "Pairing code created",
  "Job retried".
- Status copy is measured, not vague: "Synced 2 minutes ago", "3 jobs running · 1 failed",
  "1,240 words read this week" (only when measured). 
- Trust notes are plain and specific ("Counts from your server", "Stored on your server; no
  analytics"); never claim checks that are not performed.

---

## 8. Implementation phases

Order keeps each step reviewable and shippable.

### Phase A — Tokens, dark palette and phone shell

1. Add `packages/client/src/theme.blood`: dark tokens from §2.1, spacing/radii/type scales,
   `contrast()` helper; mirror tokens in `admin.css` variables.
2. Refactor style helpers in `ui.blood` to use tokens (replace hardcoded colours in helpers
   first; then screen-level palette literals incrementally). Delete `#84767a` hint colour;
   standardize `ink.faint`.
3. Phone shell (historical phase note, current design 13): **4-tab** bottom nav (Home/Library/Explore/More) with More sheet holding Imports/Activity/Devices/Options/Account (revised from the initial 5-tab plan); app bar; pushed-screen Back/top bar; safe-area CSS (Web) and live JNI WindowInsets
   (Android); remove hardcoded 36–38pt top padding; 44pt hit boxes for controls/chips/fields.
4. Add contrast model test; add phone viewport smoke screenshots (390×844) before/after.

**Exit checks:** tokens used by helpers; contrast test green; phone shell reaches all routes
(including More → Devices/Options/Account); no clipped labels at 360pt; Web safe-area padding
present; Android emulator status/nav bars clear content.

### Phase B — Icons, notices/Undo, overlays and sheets

1. Shared icon module (`icons.blood`) + Web stroke/tri/icon painter in `render.js` (or asset
   fallback); replace `admin.css` mask selectors and ignored `icon`/`aria` args; wire active
   nav markers and action tile icons.
2. Notice queue/rail per §4.5: model type/queue, shared renderer overlay, auto-dismiss/countdown,
   Undo/Retry action, live-region wiring; migrate screens batch by batch (start: imports,
   jobs, devices, options, metadata, covers, organize) and delete old per-screen notice fields.
3. Shared modal/bottom-sheet component with overlay/backdrop/focus/Back handling; move delete
   confirmation, revoke confirmation, phone filters, card quick actions, More menu, and phone
   form flows onto it.
4. Add touch target/empty-state components and apply to Imports/Jobs/Devices/Acquisition/Imports
   empty states and no-match states.

**Exit checks:** Android shared screens show icons matching Web; delete/revoke confirm in a
sheet without overflow clipping; notice appears above bottom nav with safe inset; Undo reverses
eligible action and queue shows +N; Web+Android a11y attributes present for selected chips/toggles;
Play/emulator check of TalkBack announcements if available.

### Phase C — Work detail tabs, catalog/filters sheet, motion and dashboard

1. Work detail: tabs About / Reading / Copies / Metadata; phone Back top bar; sticky
   bottom action bar; Edit/Save/Cancel flow; More menu with Delete confirm sheet.
2. Phone filter sheet + active filter chips + sidebar "+N more" expand; consolidate phone
   toolbar layout; catalog quick-action sheet on cards/rows.
3. Motion tokens: selection spring, panel/screen fade, sheet transition, notice fade, cover fade;
   verify reduced-motion cut mode on both hosts; keep scroll performance unchanged.
4. Dashboard readouts + reading activity bars; tabular numerals; job/import measured status lines;
   skeleton/quiet loading states; phone 2×2 stat cards.
5. Copy pass: Activity naming, consequence copy, notice wording, trust line.

**Exit checks:** all work-detail actions reachable in phone width without horizontal scroll;
filters apply from sheet with live count; motion disabled under reduced motion; dashboard values
match API data; screenshots for phone + desktop dark; existing Web real smoke and Android UX
suites updated and green.

### Phase D — QA and evidence

- Extend `packages/web/scripts/web_real_smoke.py` with 390×844 screenshots for login, home,
  2-col library, filter sheet, work detail tabs, imports review, activity, devices, options, More
  sheet, notice/undo, delete confirm, empty states.
- Extend Android emulator UX runtime with Back from sheets, safe-area inset checks,
  notice visibility, icon rendering, 44pt hit assertions where possible, and reduced-motion run.
- Add model tests for palette contrast, notice queue ordering/expiry, and any pure phone-layout
  helpers.
- Record evidence under existing `packages/web/evidence/` and `packages/android/evidence/ux/shots/`;
  update design 09's verification matrix when Phases 3–5 overlap.

---

## 9. Risks, constraints and open questions

- **Toolkit support:** `pkg/ui` (current pin Blood v0.0.28; v0.0.23 when this plan was written) exposes springs, transitions, overlays and canvas, but the
  Web renderer currently paints only quads and text; Android Vulkan paints strokes/tris/icons.
  Verify every new overlay/motion/icon path on both hosts early in Phase B; if the Web painter
  slips, use shared image icons first.
- **Undo is capability-limited:** only offer Undo where an inverse request exists and succeeds;
  otherwise use a consequence-confirming sheet. Test server errors during Undo (notice should
  report failure and keep state truthful).
- **Bottom nav change:** replacing inline nav items with four tabs (Home/Library/Explore/More)
  plus the More sheet changes navigation tests and habits; keep all routes reachable and update
  UX scripts in the same change (the current `ux_runtime_test.py` still has old tab coordinates and
  needs refresh); confirm "More" lists Request a book when enabled, Imports, Activity, Devices,
  Options and Account/Sign out.
- **Edge-to-edge Android:** WindowInsets acquisition must work on API 28–35 and with gesture and
  button navigation; reuse native host's JNI bridge and add an emulator test before removing the
  fixed top pad.
- **Shared dark-only vs native reader themes:** shared management screens stay dark while native
  reader keeps Dark/Sepia/Paper/OLED/Warm themes and Serif/Sans/Mono typeface; the transition between Work detail (dark) and Reader (selected theme) should be clean, not flashing an opposite theme. A shared light/paper theme is a future design, not this one.
- **Density vs touch:** enlarging controls to 44pt will make some desktop/phone panels taller;
  keep visual chrome compact inside 44pt hit boxes and verify no phone screen requires excessive
  scrolling. Avoid shrinking text below the type scale to compensate.
- **Chart data honesty:** only chart values the API actually returns; if reading-event timestamps
  are unavailable, start with library composition/format bars and add time-based activity later.

---

## 10. Non-goals checklist for reviewers

- [ ] No light/paper theme, no theme picker in shared UI.
- [ ] No shortcut sheet, extra global keyboard shortcuts or keyboard grid navigation. *(The `Cmd/Ctrl+K` command palette shipped later in the design 11 follow-up and is documented in design 13.)*
- [ ] No glass/blur/glow over content; no gradients on chrome; no second accent colour.
- [ ] No hover-only actions; every phone target >=44pt with safe-area/inset handling.
- [ ] No raw colour literals in new screen code after Phase A; tokens + contrast test only.
- [ ] No fake Undo or fake measurements; copy states what is true.
