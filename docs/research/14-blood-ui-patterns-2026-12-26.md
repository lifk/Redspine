# 14 — Blood UI patterns on GitHub and what Redspine should improve

**Investigated:** 2026-12-26 (some repos pushed 2026-12-27 UTC)  
**Question:** fresh GitHub pass over Blood apps and their UI patterns; what does Redspine's Web/Android UI do differently, and what is worth improving next?  
**Scope:** 26 UI-relevant repositories cloned and read at source level (25 current/new + the previous survey's core references), plus the 190-entry `neiii/awesome-blood` list and the top 50 repositories for `topic:blood-lang` (836 results on 2026-12-26). Focus is code-level UI patterns, not runtime benchmarks.  
**Tags:** `[V]` locally verified by reading/running scripts here, `[C]` repo/README/release claim not independently re-run, `[I]` recommendation.  
**Baseline:** Redspine pinned to Blood v0.0.23; shared UI in `packages/client/src/ui.blood`, Web host in `packages/web`, Android host/native UI in `packages/android`.

---

## 1. Bottom line

- The Blood UI ecosystem got noticeably more **systems-minded** since [note 12](12-blood-ui-design-survey-2026-12-25.md): apps now ship explicit token structs with light/dark looks, measured contrast, motion specs with reduced-motion rules, keyboard-first command surfaces, and undo/notice systems `[V]`.
- The closest references to Redspine are not the web showcases but **desktop `pkg/ui` apps using the same `ui.View` API we use**: `ferdousbhai/omashop`, `goamaan/Vein`, and `fairly-certain/cradle`. Their patterns (palette helpers, keyboard focus, overlays, springs, status line, vector icons, undo/toast) can be ported to `packages/client` without changing the toolkit `[V]`.
- Our shared UI is already large (5,189 lines) and has good bones — warm dark palette, warm book-cover fallbacks, responsive breakpoints, mobile nav, sidebar libraries/shelves, workbench-ish pages — but it is still **dark-only and ad hoc**: **346 `ui.Color.srgb(...)` calls with 96 distinct colour literals**, 165 inline styles, no theme struct, no motion/springs, no overlays/dialogs, only **2 keyboard bindings**, and **50 separate error/notice string fields** `[V]`.
- Icons are a Web-only CSS overlay keyed on English `aria-label`s; the shared UI literally ignores its `icon` and `aria` arguments, so **Android shared screens have no icons at all** `[V]`. The Web renderer also does not paint the stroke/tri/icon planes it already pulls from wasm `[V]`.
- The highest-value next moves (no app-code edits made here, since another session is in the app code): **shared theme/tokens + light mode; one notice/undo rail; command palette + shortcut help; real modal/sheet component; cross-platform icon system; keyboard selection/focus in catalog; tabs/sticky actions in work detail; tabular readouts + a reading activity chart; 44pt touch targets + safe-area/insets; accessibility announcements/state flags** `[I]`.

---

## 2. What is new or active since note 12

### 2.1 New/active UI repos worth reading

| Repo | Activity / size | Why it matters | Files to read |
|---|---|---|---|
| **`goamaan/Vein`** | v0.1.0, new, 6★ `[C]` | macOS file manager built on `pkg/ui` — closest app to Redspine in interaction model: sidebar/rail, tabs, list/grid, details pane, **⌘K command palette**, shortcut sheet, **toast with Undo**, **100-change undo history that survives restart**, one always-confirm action (delete), contrast-audited palette, 4pt spacing + type scale | `src/look.blood`, `src/window.blood`, `src/sheets.blood` |
| **`ferdousbhai/omashop`** | active, new to awesome-blood, 18 MB repo `[V]` | Same `ui.View<Msg>` API as Redspine: `Palette` struct with `default_dark()` / `default_light()`, **WCAG contrast + `readable()` text adjustment**, responsive photo grid, single selection ring with reserved ring gap, **roving keyboard selection + Tab focus**, `Ctrl+1..4` tabs, `v.key` bindings, **overlay modal with `overlay: true, blocks_input: true`**, keyboard help overlay, status line, light/dark themes | `src/theme.blood`, `src/app_view.blood`, `src/app_runner.blood` |
| **`fairly-certain/cradle`** | active, Blood 0.0.23 `[C]` | Desktop launcher on `pkg/ui`: **GPU vector glyph drawing** (`icons.blood`), **springing selection highlight** (`v.spring(..., ui.motion.LEAD)`), left list + fixed 320pt inspector + collapsible bottom logs drawer, keyboard chords with `⌘/Ctrl` labels, quiet background status line, two-line empty states with next action | `cmd/cradle-gui/app.blood`, `cmd/cradle-gui/icons.blood` |
| **`louishuyng/muoi`** | 6★, active, new `[C]` | Raycast-like macOS launcher with unusually good design docs: **`docs/interface.md`** (one word per idea, row anatomy, colour rules, glass rules, what stays solid) and **`docs/motion.md`** (named springs, no key waits for motion, reduced motion = one step); live preview swatches, window-size mini pickers, custom notch slider, tab folds | `docs/interface.md`, `docs/motion.md`, `src/panel/tabs.blood`, `src/settings/appearance.blood` |
| **`G-man3207/Hemoglobin`** | 50★, v0.2.0 `[C]` | Clean-room browser with its whole chrome written as a styled HTML page passed through its own engine: light/dark token sets, private-window red palette, tab strip with container-query collapsing, host-only-address highlight, find bar, suggestions listbox, segmented choices, one notice, tooltip key hints, ARIA roles/labels everywhere, reduced-motion rule, and a full AT-SPI accessibility tree | `ui/interface.blood`, `ui/keys.blood`, `access/access.blood` |
| **`tuancookiez-hub/bone-native`** | 65★, Blood 0.0.24 PR merged `[C]` | Android/iOS UI in Blood: `press_opacity/press_scale/press_background`, **`press_area` for 44pt hits around small marks**, roles/labels/checked/selected, tabs/sheets/navigation, safe `env.top/bottom`, status-bar polarity, tabular numbers, rolling number + inline delta example, calm note copy ("Counted on this phone. Nothing is sent anywhere.") | `bone/style.blood`, `bone/view.blood`, `examples/looks/app.blood`, README |
| **`inertia026/blood-writer`** | active, 2026-12-26 compact view commit `[V]` | Custom-painted Windows office UI: 8 themes (2 dark), **focus mode**, **compact one-row bar**, collapsible side-tab panels, tooltips that name the shortcut ("Save Ctrl+S"), status bar with page/words/zoom, menu with pinned headers/footers and roll indicator, swatch/checkbox drawing, modal scrim dialog | `theme.blood`, `ui.blood`, README |
| **`mysbryce/oxy`** | 6★, new `[C]` | Blood desktop framework with 50+ components (button, field, combobox, tabs, sidebar, card, item, table, chart, alert, empty, progress, skeleton, kbd, dialog, drawer, menu, popover, tooltip, **toast**, **command**) plus a CSS-like `.style` system with light/dark and system settings. Useful as a **component taxonomy and API checklist** | `site/content/en/components.md`, `site/content/en/style.md` |
| **`fcaravaca/hemocharts`** | active, new `[C]` | Chart library with **`hemocharts.ui` adapter for `ui.View`** (Rect/Circle/Text/Line prims) and ready themes: `Theme.light()`, `.dark()`, `.blood()`, `.blood_paper()`, `.blood_vault()` | `packages/core/theme.blood`, `packages/ui/adapter.blood` |
| **`TylerJNewman/claret`** | v0.9.1, new to awesome-blood `[C]` | macOS launcher: AppKit panel with accent bar (2px), icon tile, monospaced path detail, running dot, Return hint in accent, popover/HUD material, light/dark palette struct; keyboard-first results/sections | `blood/ui.blood`, `blood/mac/bc_panel.m` |
| **`tunnckoCoreHQ/hyper-blood`** | 15★, v0.5.0 `[C]` | Web framework docs site: dark blood palette; **errors use amber because the accent is red already**; current nav gets accent wash + accent text rather than generic gray | `site/theme.css` |

### 2.2 Still-strong prior references (rechecked)

- **`anomalyco/crypt`** — `docs/style.md` remains the deepest written UI system in the ecosystem: four flat tiers, Detent controls (well/key/cell/keycap), concentric radii (`inner = outer - inset`), 80–200ms interruptible motion, press travel 4%, one notice at a time with countdown + Undo history + "+N waiting", and **measured WCAG contrast tables per theme**. It now also has an actual Blood tokens file (`client/tokens.blood`) and a keyboard shortcut editor with presets/overrides/reset (`client/keymap_view.blood`) `[V]`.
- **`Den1zzDev/qr.den1zz.dev`** — `DESIGN.md`/`PRODUCT.md` still the best short product+design spec: named rules (one signal colour, flat trays, measured contrast, "say what is checked", no wizard) `[V]`.
- **`OneNoted/blood-lode` / `blood-rivet` / `blood-galley`** — light + dark CSS variable sets, `:focus-visible` with 2px outline, `tabular-nums` on metrics, `kbd` chips, responsive grids down to 460px `[V]`.
- **`erkamyaman/blood-native`** — `docs/GUIDE.md` documents native screens/sheets/tabs, presses, haptics, reduce motion, and accessibility roles `[V]`.
- **`adonm/blood-web` / `vixen`** — v0.12.0; Vixen's internal pages use clean system-ish HTML/CSS tokens; mostly relevant for browser chrome/reader rather than admin UI `[C]`.
- **`luisfelipeluis49/blood-pdf`**, **`turdutra/venna`**, **`saahiyo/BloodMesh`**, **`adonm/vixen`** — unchanged direction from note 12 (comparison site typography, server-rendered responsive reader UI, studio keyboard modes/inspector) `[V]`.

---

## 3. Cross-cutting patterns worth adopting

### 3.1 A palette/theme struct with light + dark and contrast checks

- **Crypt** keeps every colour in `Look` (dark + light) and checks contrast on every fill; **Omashop** has `Palette { light, bg, surface, surface_alt, border, fg, fg_bright, muted, accent, accent_fg, selection, green, yellow, yellow_text, red, cyan, radius }` with `default_dark()`, `default_light()`, `contrast()`, and `readable()` that nudges text toward bright ink until it reaches 5.6:1; **Vein** lists palette constants with a comment that FAINT is still 4.5:1 on every surface; **Muoi** defines colours by semantic job (accent = "now", ink = value, muted = rest) and never uses accent for a persistent state; **Oxy** gives users light/dark rules in a style system `[V]`.
- **Our gap:** `packages/client/src/ui.blood` has **346 `ui.Color.srgb(...)` calls with 96 distinct colours** and 165 inline `ui.Style { ... }` expressions; there is no theme/palette type, no light theme, and no contrast test `[V]`.
- **Concrete fix:** new `packages/client/src/theme.blood` with `Look` (canvas/tray/card/float/sheet/line/ink/ink_soft/muted/faint/accent/accent_hover/pressed/danger/success/warn/focus, radii, spacing, type sizes) for dark + paper/light; `Look.dark()` keeps the existing warm-wine identity, `Look.light()` maps to warm cream/paper; add `contrast(a,b)` in Blood and a model test that asserts all text/background pairs >= 4.5:1 (allowing >= 3:1 for non-text markers). Start by replacing the repeated style helpers (`ui_field_style`, `ui_primary_style`, `ui_card_style`, `ui_panel_style`, etc.) rather than all 346 calls at once.

### 3.2 Motion with named tokens, press feedback, reduced motion

- **Muoi** `docs/motion.md`: result first, blood follows; new key just changes the goal; **Reduce Motion ends every motion in one step**; rest costs no frames; numbers documented (selection pull 0.26s no bounce, tab edges 0.2/0.36s, etc.). **Cradle** uses `v.spring("sel-y", top, ui.motion.LEAD)` under the selected row. **Crypt** keeps all utility motion 80–200ms, press gives 4%, nothing overshoots except explicit pops, and Reduce Motion turns travel/scale into cuts while keeping short fades `[V]`.
- **Our gap:** shared UI has **0** `v.spring`, `ui.motion`, `transition`, `fade_enter`, or `fade_exit` usages `[V]`. Web has a few CSS-only animations (`admin.css`: auth enter 320ms, cover fade 260ms, nav-marker 220ms) with a global reduced-motion rule; Android has `reduce_motion` wired in `packages/android/abi.blood` to `ui.Window.prefer(.Reduced)`, but shared UI does not use motion at all `[V]`.
- **Feasibility:** the pinned `pkg/ui` already exposes `ui.motion.{INSTANT,SNAP,SETTLE,REFLOW,GLIDE,MORPH,POP,DRIFT,SWIFT,LEAD,TRAIL,CAMERA}`, `v.spring(key, target, token)`, `Style.fade_enter/fade_exit`, `Style.transition/animate`, and press opacity/background `[V]`. Use `ui.motion.LEAD/TRAIL` for selection highlight, `SETTLE`/`SWIFT` for panels/sheets (<=200–300ms), subtle `fade_enter` on screen/panel mount, and keep everything interruptible; test with reduced motion on both hosts.

### 3.3 Keyboard-first surfaces: cursor, palette, shortcut help

- **Vein**: `⌘K` commands palette, `⌘F` search, `⌘1..9` tabs, shortcut sheet; footer hint `⌘K for commands`; arrows move, Return opens, Esc backs out `[V]`.
- **Omashop**: arrow keys move a grid selection by a full row, Enter opens, Esc backs out, `Ctrl+1..4` tabs, `?`/F1 opens a **Keyboard help overlay** implemented as an `overlay: true, blocks_input: true` sheet with key/description rows; selection ring drawn in reserved 4pt gap so marking never shifts layout; Tab focus-to-card syncs selection `[V]`.
- **Cradle**: global `v.key` bindings, search field takes focus with `⌘K`, ↑↓/Enter/Esc attached to the field so they are not eaten on macOS, quick-launch `⌘1..9` `[V]`.
- **Crypt/Muoi/Hemoglobin** all describe a "there is always a cursor" rule and visible focus rings `[V]`.
- **Our gap:** only two `v.key` calls exist in the entire shared UI (Enter in setup/login fields) `[V]`; no command palette, no help overlay, no focus-visible/selection styling beyond Web CSS `aria` mirror focus rings. Web's DOM accessibility mirror gives Tab order, but the app itself has no keyboard shortcuts.
- **Concrete fix:** add `Help` overlay and `Command palette` overlay built on `ui.Style { overlay: true, blocks_input: true }`; bind `⌘/Ctrl+K` palette, `/` search, `?` help, `Esc` back/close, arrows/j/k selection, Enter open; render key caps (`Kbd`) with platform wording; show shortcut hints in palette/help. Use `Msg` variants in the model so Web and Android both inherit it. Keep touch equivalents for every shortcut.

### 3.4 One notice system with Undo, and safe destructive actions

- **Crypt**: exactly one notice component for everything (done+Undo, errors, durable problems) with class priority (+N waiting), countdown bar, Esc/F6 handling, and an Undo history reachable with Z; errors from a field stay at the field `[V]`.
- **Vein**: toast overlay (`overlay: true, blocks_input: false`) with text + Undo button at bottom; **undo covers the last 100 changes and survives restart**; the only thing it cannot undo (delete) asks first with a dedicated sheet explaining consequences; clash sheet offers Replace/Merge/Keep Both/Skip with scope `[V]`.
- **Hemoglobin**: single `#notice` status region; inline confirmations/errors stay in dialogs/fields `[V]`.
- **Our gap:** model has **33 `*_error` and 17 `*_notice` fields (50 total)** rendered at scattered places in each screen; no auto-dismiss/countdown, no queue, no Undo; delete confirmation is inline at the bottom of the long work-detail page, not a modal sheet `[V]`.
- **Concrete fix:** add `Notice { kind: Done/Problem/Task, text, action_label, action_msg, severity, created_at/expires })` to model state; render one notice rail (bottom-left desktop / bottom above mobile nav; `blocks_input: false`, optional Undo button; 4s/6s/held times like Crypt) and migrate screens incrementally. Keep validation errors inline at fields; route unexpected API errors to the rail with Retry. Add Undo for reversible mutations where the API supports inverse (shelf toggle, metadata lock toggle, mark read/finished, collection/shelf create, cover remove -> restore?; verify server credit) and keep confirmation for delete book/revoke device; move delete confirm into an overlay modal with scrim, focus trap, and clear consequence copy.

### 3.5 Empty, loading, and error states as designed components

- **Cradle**: empty search says what happened and what to do ("No matching devices" + "Clear search or pair a phone over Wi-Fi.") `[V]`.
- **Omashop**: empty search explains next actions ("Nothing found. Try fewer words or a wider filter."); idle search offers photo actions; loading keeps prior content and says "Searching" quietly `[V]`.
- **Vein**: explicit "nothing here / unreadable / opening" states; last preview stays on screen until the next is ready (no flash) `[V]`.
- **Oxy** lists Empty, Skeleton, Progress, Spinner, Alert as first-class components `[V]`.
- **Our gap:** many empty states are single muted sentences with no action ("No acquisition requests yet.", "No jobs recorded yet...", "No paired devices yet...") and loading states are bare text; a few (dashboard empty, dashboard continue-reading) already do this well and can be the template `[V]`.
- **Concrete fix:** small shared `EmptyState { title, body, primary action?, secondary action? }` and use it across imports/jobs/devices/acquisition/catalog/all-works/metadata/no-matches; use quiet status/readout lines for background work (jobs: state, attempts, bytes/ETA/last error) and subtle skeletons/kept content for refresh instead of replacing panels with "Loading…".

### 3.6 Icons: shared vector symbol set, not DOM label hacks

- **Cradle** draws its own vector glyphs into `ui.canvas` (search, QR, camera, link, refresh, device forms) — crisp at any DPI, works on all desktop backends `[V]`. **Vein** uses `v.system_symbol` with SF Symbols. **Blood-native** uses native tab symbols on iOS and supplied 24pt icons on Android `[V]`. **Hemoglobin** uses inline SVG with `stroke="currentColor"` and `aria-label` on icon buttons `[V]`.
- **Our gap:** `packages/client/src/ui.blood` ignores `icon` and `aria` in `ui_nav_item`, `ui_mobile_nav_item`, and `ui_action_tile` (`let _ = icon; let _ = aria`), while reserving 38pt left padding for an icon that is not drawn `[V]`. Web fills the gap via `admin.css` CSS mask icons targeting `#access button[aria-label="..."]::before` (fragile, English-only, absent on Android). Web reads `strokes`, `tris`, and `icons` planes from wasm (`window.js`) but `render.js` paints only quads and text runs; the Android Vulkan renderer already paints strokes/tris/icons `[V]`.
- **Concrete fix (pick one):**
  1. **Preferred:** port Cradle's small `icons.blood` vector glyph set (`home, library, imports, activity, devices, options, plus, upload, link, search, refresh, back, chevron, close, check, alert, trash, edit`) into `packages/client`, draw with `v.canvas_static` (or extend `render.js` with a canvas stroke/tri/icon painter, since the planes are already available and Android already supports them). Drop the CSS mask rules in `admin.css`. This also makes icons work in shared Android screens.
  2. Or use a shared PNG/SVG icon asset set through `v.image`/image store on both hosts (more assets, less flexible).
  Also pass real accessible names: use the `aria` argument or `v.label`, add `aria-pressed`/selected flags for toggle-style buttons, and label icon-only actions.

### 3.7 Mobile/native touch, insets, and press feedback

- **Blood-native**: `press_area` lets a 20pt visual control react like a 44pt target; `press_opacity/press_scale/press_background`; sheets/modals/native tabs/back gesture; `v.env.top/bottom/keyboard`; status bar polarity; reduce motion jumps springs to end `[V]`.
- **Bone-native**: `padding_bottom: v.env.bottom + 12`; platform dark paper (#111111 on Android); status bar style; haptics; roles/selected/checked; tabular numeric readouts `[V]`.
- **Muoi**: theme/window-size settings show live previews; custom drag/notch slider with spring and generous hit row; reduce transparency/contrast fallbacks `[V]`.
- **Our gap:** shared UI buttons/fields are compact: fields and secondary buttons use ~8–9pt vertical padding around 13pt text (≈30–34pt tall), chips ≈24–28pt; mobile nav items are 46pt `[V]`. There is no safe-area padding in `admin.css` despite `viewport-fit=cover` in `index.html`, and **no WindowInsets/cutout handling** was found in the Android host/manifest (targetSdk 35): native screens use a fixed 36–38pt top pad and 16pt sides `[V]`.
- **Concrete fix:** increase vertical padding/hit boxes on shared fields/buttons/chips to a 44pt target (visually compact via inner panel padding if needed; or add padded hit area), apply `env(safe-area-inset-*)` on Web and real JNI WindowInsets on Android (also feed top/bottom to shared layout), use bottom-sheet style overlays for filters/actions on narrow screens, and add press scale/opacity feedback + Android haptics hooks for shelf/rating/filter toggles.

### 3.8 Dense readouts, charts, and workbench layout

- **Blood Writer** puts real measurements in the status bar ("Page 3 of 12 · 1,240 words", zoom %, annotations) and offers focus/compact modes; **Lode/Rivet/Galley** use `tabular-nums` for counts/ratios and subject-palette charts; **Hemocharts** gives us a ready chart adapter + Blood themes `[V]`.
- **Bone's looks example** pairs a huge rolling number with a small inline delta ("+218 more than last week") and a plain-language trust note; **Cradle** keeps a quiet secondary discovery status line; **Crypt** shows unread count rolling digit by digit `[V]`.
- **Our gap:** Dashboard shows 4 counts and covers, and Library header shows counts; readouts use proportional numerals (no `FACE_TABULAR_MONO` on metrics; currently only `code_st` uses it), no charts, no deltas, and some captions are generic ("in progress", "completed", "up next") `[V]`.
- **Concrete fix:** add a `ui_section_heading`-based readout strip with tabular numerals and real values (works/reading/finished/unread, pages read this week vs last, annotations, storage used, last sync age); add a compact reading-activity bar/heatmap chart via `hemocharts` (`hemocharts.ui` adapter, `Theme.dark()/light()` derived from our Look) or simple styled rects; show job attempts/bytes/ETA and rating count/source where known.

### 3.9 Accessibility rules that are tested, not implied

- **Crypt** measures contrast per theme/look on every fill; **Hemoglobin** wires roles (`tablist`, `combobox`, `status`, `alert`), `aria-selected`, `aria-expanded`, `aria-label`, focus-visible, and a real AT-SPI tree; **Blood-native** exposes roles/labels/checked/selected and a test harness; **Muoi** defines glass contrast rules and tests words over grey backgrounds `[V]`.
- **Our gap:** Web `host.js` creates polite/assertive live regions and an announcer, but `announce()` is never called (screen changes only dispatch a `redspine:screenchange` CustomEvent; notices/errors are plain text nodes, not live regions) `[V]`. Selected filter chips/files-only/grid-list/sort are custom-styled `button_box`es with no `aria-pressed`/`selected` flag (no `v.toggle` or selectable flag usage) `[V]`. The shared `aria` parameters are ignored. The sidebar "+ more libraries/shelves" text uses 9.4pt `#84767a` on `#120d10` = **4.45:1**, just under AA normal text; most other body/muted/error/success colours pass (muted 5.63, body 11.05, error 6.39, success 8.57, primary button text 6.12) `[V]`.
- **Concrete fix:** call the announcer for notice/error text and screen changes (or mount a live region per notice); use `v.toggle`/`v.selectable` or explicit flags for pressed/selected states; pass accessible labels for icon-only controls; add a small contrast unit test and a web smoke/Android UX assertion for focus-visible, reduced-motion, and 44pt targets; slightly lighten the faint hint colour or bump its size.

### 3.10 Product copy and vocabulary

- **Muoi `docs/interface.md`** has a one-word-per-idea table and row anatomy rules (name, one muted detail, one thing at right edge, titles over groups). **QR `PRODUCT.md`** keeps claims precise ("Say what is checked"). **Vein/Bone** copy states consequences before destructive/diagnostic actions ("Replace moves the old one to that disk's Trash. This can't be undone in Vein.").
- **Our gap:** mixed labels ("Activity" icon mask vs "Jobs" aria/screen metadata; "Manage"/"Done" toggle on non-manage screens; "Add book" vs "Upload file" vs "Upload a book file"); some destructive confirmations lack consequence text for irreversible effects; many transient notices do not say what changed. `[V]`
- **Concrete fix:** short glossary in the design/UI doc (Work/Book, Edition, Copy, Asset, Import, Job/Activity, Shelf, Library, Request, Claim/Suggestion, Device); align nav label and icon/aria ("Activity" or "Jobs" consistently); use consequence sentences in confirm dialogs and undo phrasing in notices ("Deleted X · Undo").

---

## 4. Audit of Redspine's current UI (grounded in source)

| Area | Current state `[V]` | Gap vs survey |
|---|---|---|
| Theme/colour | 96 distinct `ui.Color.srgb` literals, 346 calls, 165 inline `ui.Style` blocks, dark-only; no palette/theme struct; `color-scheme: dark` Web CSS | No tokens, no light/paper theme, no measured contrast test |
| Typography | Serif display face for titles/covers, sans/mono for body; sizes via `scale` plus a few `sized` | No type scale constants; metrics not tabular; no `Kbd`/keycap component |
| Motion | 0 springs/transitions/fades in shared UI; Web CSS has 3 small animations + global reduced-motion; Android host wires `reduce_motion` | No motion tokens, panel/selection feedback, or reduced-motion behavior in shared UI |
| Interaction | 2 `v.key` bindings (Enter on setup/login); no overlays/modals; delete confirm inline; no command palette/help | No keyboard shortcuts, focus cursor, palette, modal focus trap |
| Notices | 50 scattered error/notice fields rendered inline in each screen; announcer not wired on Web | No unified rail, auto-dismiss, countdown, queue, Undo |
| Icons/a11y labels | `icon`/`aria` args ignored in shared UI; Web icons via CSS masks on aria-label; Android has no icons; no selected/pressed flags; live regions unused | No shared icon system; fragile English-only Web hack; assistive state missing |
| Navigation/IA | Sidebar: Home, Library, Imports, Activity, Devices, Options; Libraries/Shelves with counts (first 6, "+N more" plain text); mobile bottom nav 46pt | No shortcuts/quick jump; "+N more" not actionable; auto facets only inside expanding Filters panel |
| Catalog | Toolbar with search/filters/files-only/sort/grid-list/add; cover grid 1–7 columns; click card opens detail; no selection state/inspector/quick actions | Could use selected-card inspector/quick actions + roving keyboard nav |
| Work detail | One long scroll of panels (hero, shelf buttons, editions, reading, edit, metadata, cover, delete zone) with Back/Manage/Edit/Refresh top bar | No tabs/sticky action bar; delete confirm inline at bottom; edit/metadata panels stacked |
| Dashboard | Greeting, 4 stat cards, quick actions, Continue reading card, Recently added grid; good empty states with actions | Static counts, no deltas/charts/quotas; tabular numbers |
| Responsive/touch | Breakpoints at 820/700/560/460 used well; mobile nav & stacked forms; shared fields/buttons ~30–34pt; chips ~24–28pt | Below 44dp targets; no safe-area/insets; filters open inline rather than sheet |
| Web host extras | DOM a11y mirror, skip link, drag-dropped files, keyboard focus outlines, reduced-motion CSS, cover fade, screen/Auth animations | Relies on CSS masks/labels; live announcements unwired; strokes/tris/icons planes not painted |
| Android native | Reader with Dark/Sepia/Light themes, display panel, TOC/search, bookmarks/highlights; shared screens for management; hardware Back returns to settings | Shared screens lack icons; fixed top padding 36/38; no WindowInsets; haptics not used; small segment buttons (28–32pt) |
| QA/evidence | Web real smoke screenshots (catalog/dashboard/work/imports/etc.), Android emulator UX suite 32/32, model tests 51/51 | No automated contrast/theme/focus/target checks; no light-theme screenshots |

---

## 5. Prioritized improvements (proposed, no app-code edits made)

> Implemented design for the dark/phone slice (themes and keyboard UX deferred): [design 10 — Dark and phone UI system](../design/10-dark-phone-ui-system.md).

### P0 — foundations and consistency

1. **Theme/tokens module + light theme** (`packages/client/src/theme.blood`): `Look` struct for dark + paper/light, type/spacing/radius constants, `contrast()` helper, and model tests asserting >=4.5:1 for text pairs (fix `#84767a` hint). Replace style helpers first, then inline colours. Align with Android reader's Dark/Sepia/Light choices (shared UI can default to dark, offer paper/light in Options or follow host preference).
2. **Single notice rail + Undo**: model `Notice` queue/active notice; overlay rendered bottom-left (desktop) / above mobile nav; 4–6s auto-dismiss with countdown, Undo where reversible; move the 50 per-screen fields over incrementally (start: device revoke, sync compact, cover, metadata, import reject/approve, jobs, options, organize); wire `announcer`/live region and Android a11y.
3. **Overlay/sheet component + keyboard shortcuts**: reusable modal (scrim, `overlay: true, blocks_input: true`, Esc/back close, focus trap); command palette `⌘/Ctrl+K`, `/` search, `?` shortcut sheet, `Esc` back, arrow/j/k selection, Enter open; move delete confirmation into a modal; use sheets for mobile filters/actions. Reference: Omashop `draw_overlay`/`bind_keys`, Vein `finder`/`shortcuts`/`sheets`, Cradle bindings.
4. **Shared icon system**: stop ignoring `icon`/`aria`; add vector glyphs (`icons.blood` from Cradle style) + paint Web `strokes/tris/icons` in `render.js` (or shared image icons) and remove `admin.css` mask icon selectors. Pass accessible names consistently.
5. **Touch targets, insets, platform polish**: 44pt minimum hit areas in shared UI (and native reader segments), Web `env(safe-area-inset-*)`, Android JNI WindowInsets feeding shared/native layout, Android hardware Back handling for shared screens (Phase 3 synergy), haptics on toggle/shelf/rating.

### P1 — library workbench UX

6. **Catalog selection + inspector/quick actions**: selected card state (ring in reserved gap), keyboard navigation (arrows by column count, Enter open), optional right inspector/slide-over on wide screens with cover, title/author, format/status, progress, shelf toggles, Read/Continue/Details; quick shelf/add actions from selection.
7. **Work detail tabs/sticky action bar**: Overview / Reading / Copies & editions / Metadata / Cover (or sticky top bar with Back, Read/Continue, Shelf, Edit, More menu); keep Manage mode controls; move metadata/edit panels behind tabs/sheets to shorten the scroll.
8. **Dashboard readouts + activity chart**: tabular numerals (`ui.FACE_TABULAR_MONO` for numeric values), real counters/deltas (pages read this week vs last, annotations, books added, storage/sync age), compact reading-activity chart via `hemocharts.ui` or simple rects; rating count/source, job attempt/bytes/ETA inline.
9. **Motion tokens + reduced motion**: selection spring (`LEAD/TRAIL`), panel/screen `fade_enter` + short sheet transition, press feedback; verify reduced-motion on Web (`matchMedia`) and Android (`reduce_motion`) and add snapshot/smoke checks.
10. **Designed empty/loading states**: shared `EmptyState` with title, guidance, primary action; skeleton/quiet loading keeping old content; measured job/import status lines; reuse existing dashboard empty states as the pattern.
11. **Sidebar and filters**: make "+N more libraries/shelves" an expand/collapse action (or scroll list); add facet sections (Authors/Series/Genres with counts) to sidebar on wide screens; on mobile present filters as a bottom sheet with active-chip summary; consistent labels ("Activity"/"Jobs").
12. **A11y/QA harness**: accessible names/selected states, live announcements, contrast unit test, screenshot checks for light/dark + mobile + focus-visible + reduced motion; extend existing web smoke/Android UX tests rather than new tooling.

### P2 — polish and identity

13. **Cover-derived hero accent**: subtle edge/hero tint from cover colours on work detail only, keep chrome neutral (QR/Crypt rule: accent never fills surfaces or colors text).
14. **Session-expiring Undo history / preferences**: Vein-style undo list (bounded, survives reload if prefs stored; Web storage/Android config); persist theme choice on both hosts; reader handoff action from shared detail on Android (Phase 3).
15. **Context/overflow actions**: right-click/long-press shelf/move/read/delete on cards/rows; visible overflow menu on touch; key hints in tooltips (Blood Writer pattern).

---

## 6. Things to avoid (from the same repos)

- **Do not turn the catalog into an IDE.** Workbench density helps metadata/jobs/imports; keep the library cover-forward, warm and calm (note 12, Crypt/Muoi restraint).
- **Do not copy glass/glow or multiple accents.** Muoi's glass rules and QR/Crypt specs all converge on flat opaque tiers + hairline edges; one accent for action/selection/focus; status colors with icon/words, never color alone (Hyper-blood uses amber for errors when accent is red).
- **Do not hard-code one language's labels into styling or accessibility.** Our Web CSS masks key on English `aria-label`s; that breaks with copy changes/localization and leaves Android behind.
- **Do not hide state behind hover or keyboard only.** Every shortcut needs a visible/touch route; every status/measurement should say what is measured or explain why not (QR "say what is checked").
- **Do not ship a theme without measuring it.** Add the contrast check when adding light/paper mode rather than catching failures after screenshots.

---

## 7. Quick reference list (local clone paths for follow-up)

Cloned during this check under `/tmp/opencode/ui-survey-1226/` (ephemeral; earlier survey cache remains at `/home/luis/.cache/opencode/blood-ui-survey/repos/`):

- `goamaan_Vein/src/{look,window,sheets}.blood` — palette/type scale, ⌘K command, toast+Undo, sheets, contrast-audited constants
- `ferdousbhai_omashop/src/{theme,app_view,app_runner}.blood` — `ui.View` palette dark/light, contrast helper, grid keyboard nav, overlays, help
- `fairly-certain_cradle/cmd/cradle-gui/{app,icons}.blood` — `pkg/ui` vector glyphs, spring selection, inspector + drawer, chords, empty states
- `louishuyng_muoi/docs/{interface,motion}.md` + `src/settings/appearance.blood` — vocabulary/colour/motion rules and live previews
- `inertia026_blood-writer/{theme,ui}.blood` — focus/compact bars, shortcut tooltips, status readouts, themes
- `G-man3207_Hemoglobin/ui/{interface,keys}.blood` + `access/access.blood` — complete UI CSS tokens/ARIA/reduced motion/accessibility tree
- `tuancookiez-hub_bone-native/bone/{style,view}.blood` + `examples/looks/app.blood` — press areas, roles/labels, safe areas, rolling readouts
- `erkamyaman_blood-native/docs/GUIDE.md` — native screens/sheets/tabs/presses/motion/accessibility
- `fcaravaca_hemocharts/packages/{core/theme,ui/adapter}.blood` — chart themes + `ui.View` adapter
- `anomalyco_crypt/docs/style.md` + `client/{tokens,motion,keymap_view}.blood` — tiers/controls/motion/contrast/notice/undo references
- `mysbryce_oxy/site/content/en/{components,style}.md` — component taxonomy + styled native window system
- `TylerJNewman_claret/blood/mac/bc_panel.m` — AppKit row/inspector visual traits
