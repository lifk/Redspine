# 12 — Blood web UI and Android app design survey (2026-12-25)

**Question:** across the GitHub projects in awesome-blood, which have a web UI or Android app, and what can Redspine learn from their design patterns and style?  
**Method:** checked all 160 entries in `neiii/awesome-blood`'s `projects.json` (2026-12-25), cloned **38 repositories**, and inspected their HTML/CSS/Blood UI code, design docs, READMEs and screenshots. Excluded pure CLI/TUI tools and backend-only libraries from the visual review, except where they inform a UI pattern.

- **31** audited repos ship a browser UI or browser demo/playground.
- **1** is an Android/iOS UI framework: `erkamyaman/blood-native`.
- **4** adjacent native desktop UIs (not web/Android, useful for style/motion): `cmdr-chara/blood-glass`, `GabrielCoelhoCruz/systole`, `inxilpro/napkin`, `neiii/blood-totem`.
- **1** desktop browser shell: `adonm/vixen`.
- **1** audited repo was backend-only JSON services (`turdutra/homelab-services-blood`).

---

## 1. Inventory: what exists and how it looks

### 1.1 Workbench / studio web apps (the richest pattern family)

| Project | UI signature / style | Useful idea |
|---|---|---|
| **Lode** (`OneNoted/blood-lode`) | 3-column Git reader: history timeline rail, commit overview/bar chart, diff pane; violet/lavender + warm white; light + dark; compact 62px top bar | Dense readable diff workbench, semantic layer colors, keyboard-first navigation, clean tokenized CSS (`--paper`, `--rail`, `--rule`, `--violet`, `--up`, `--down`) |
| **Folio** (`OneNoted/blood-folio`) | Spreadsheet editor: green/pine on cream, formula/format/insert tabs, grid with computed column widths, yellow cell highlights | Domain-derived green palette; spreadsheet cells and number formatting as content-first UI; container-aware column sizing |
| **Etch** (`OneNoted/blood-etch`) | PCB studio: pale cyan/white “film” and deep teal “table” themes, red front / blue back copper colors, canvas + inspector + status math | Two purpose-built themes for the same data; semantic colors (front vs back, grid, plating); status line with measured checks |
| **Hearth** (`OneNoted/blood-hearth`) | WASM inspector: disassembly list, stack/locals panels, timeline scrubber, pale blue technical palette | Explainability through synchronized panes; current step/selection highlighted without modal dialogs |
| **Farad** (`OneNoted/blood-farad`) | Circuit simulator: left graph library, oscilloscope plot with colored traces, spectrum/table tabs, pale mint/cream | Data plots use direct color coding with labels; live readout table beside chart |
| **Ridgeline** (`OneNoted/blood-ridgeline`) | Terrain workbench: island map, map overlays, right inspector/computed facts; sand/sea/ink cartographic palette; National Park display font | Subject-matter palette and typography; map is the hero; numbers are shown as computed evidence |
| **Rivet** (`OneNoted/blood-rivet`) | Parametric CAD studio: dark slate/teal, left feature tree, central 3D viewer, right property inspector, bottom action/transport | Clear hierarchy of object tree → canvas → properties; compact controls; separate marketing viewer from editor |
| **Shuttle** (`OneNoted/blood-shuttle`) | Grammar explorer: token table left, parse tree/railroad center, grammar source right, progress footer; mint/indigo/violet | Three linked representations; tabbed inspectors; “28 of 36” progress as a persistent state readout |
| **Groove** (`OneNoted/blood-groove`) | Audio workstation: dark + amber/teal waveform, montage, rehearsal/study/trim views, timeline clip bands | Transport controls at top, content canvas center, detail/controls below; color identifies track/category, not decoration |
| **Soundloom** (`OneNoted/blood-soundloom`) | DAW-like arranger/studio: dark teal, transport bar, grid with colored clip blocks per instrument/category | Dense timeline editing with stable spatial positions; strong color coding paired with labels |
| **Optic** (`OneNoted/blood-optic`) | Image darkroom: warm dark shell, before/after split canvas, right slider inspector, bottom filmstrip | Comparison affordance is central; image dominates while controls stay in a narrow inspector |
| **Galley** (`OneNoted/blood-galley`) | Typesetting workbench: manuscript editor left, paginated preview center, page/status inspector, teal + warm paper | Live output preview with measured status (“2 pages, 6 KB, set in 17 ms”) |
| **BloodMesh** (`saahiyo/BloodMesh`) | Dark geometric image studio: glassy panels over charcoal, red gradient primary action, 318px inspector, transport/timeline, numbered view modes 1–5 | Explicit mode switcher (Artwork/Layers/Wire/Heat/Compare), keyboard shortcuts + timeline, right inspector; glass/glow used sparingly |
| **Blood React Compiler playground** (`saadel/blood-react-compiler`) | 3-pane live compiler (input / compiled JS / IR), dark slate + red active border, tabbed panes, status strip with parity/timing/metrics | Developer-tool density without visual clutter; live diagnostics/metrics always visible; stacks cleanly under 960px |
| **Vixen** (`adonm/vixen`) | Desktop browser shell over pure-Blood web engine; minimal chrome; `vixen://` internal pages | Not a web app per se, but relevant for reader/browser chrome and isolated content capability design |

### 1.2 Reader, planner and creation tools

| Project | UI signature / style | Useful idea |
|---|---|---|
| **Crypt** (`anomalyco/crypt`) | Light + dark email app: four flat tonal tiers (canvas/tray/float/sheet), one accent, 36px list rows, command menu, single notice/undo area; no gradients/glows | Best “serious app” system in the survey: Strata × Detent depth, keyboard-first list, command palette, unified notices, density with restraint |
| **Venna** (`turdutra/venna`) | Server-rendered feed reader/PWA; system font, sticky header, 240px sidebar + stream list, light/dark CSS vars, mobile `<details>` sidebar, offline page | Lightweight progressive UI with no heavy SPA; safe-area insets; mobile collapse; ratings/votes as inline controls |
| **qr.den1zz.dev** (`Den1zzDev/qr.den1zz.dev`) | Single-column AMOLED black “glass-panel workbench” with one cyan signal, pill buttons, 16px trays, 44px inputs, mobile quick-action bar, measured contrast pill | Explicit design spec with named rules; one accent rule; measured consequences, not vague status; offline PWA; native controls; strong a11y checklist |
| **Daybook** (`OneNoted/blood-daybook`) | Warm orange/cream calendar planner; agenda/planner/finder tabs; large editorial date, timetable of availability, compact right roster | Warm/light technical UI; time blocks and availability as legible horizontal bands; clear primary “when” answer |
| **Nightjar** (`OneNoted/blood-nightjar`) | Blue/teal transit planner: trip list left, map center, route timeline below, guide/offline pages | Multi-pane map + itinerary; persistent route context; accessible touch targets and offline behavior |
| **Apogee** (`OneNoted/blood-apogee`) | Low-poly mountain flight game; bright landscape, minimal HUD, bottom command strip | Game/HUD can be minimal: scene is the UI; controls are a short row of labeled actions |
| **Cartograph** (`OneNoted/blood-cartograph`) | Sailing/trading game: sea chart, parchment/gold typography, right logbook panel, bottom status/action bar | Map-first layout with an inspector sidebar; sticky current-action strip; color-coded HUD resources |
| **Fulcrum** (`OneNoted/blood-fulcrum`) | Physics workshop: cream/teal/orange technical canvas, left tool rail, top transport, right properties, bottom graph | Shows light technical UIs can still feel crafted and dense; tool rail + inspector pattern |
| **dropet** (`raythurman2386/dropet`) | 120×80 pixel pet rendered in canvas; matching retro page; pixel-art HUD hearts/bar; Feed/Play/Poke/Wash controls | Very strong subject-specific art direction; fixed pixel canvas + crisp scaling; same content in terminal/native/browser |
| **Bloodbender** (`luiscleto/bloodbender`) | Browser Minesweeper site; cinematic crimson/black, bold condensed title, modal-style hero art | Game branding can carry the page; high contrast and one dominant mood |
| **Santa vs Everybody** (`nathanqueme/santa-vs-everybody`) | 3D browser game HUD: top health bars, bottom action controls, responsive touch joystick/buttons, pause/help menu with keycaps | Mobile controls only when `pointer: coarse`; safe-area insets; keyboard help rendered as real keycaps; clear paused state |
| **mandelblood** (`fbehrens/mandelblood`) | Fullscreen canvas fractal explorer; glass HUD cards, bottom control dock, stats grid, explainer `<dialog>` | Canvas-first with compact overlay HUD; shortcuts in titles + buttons; dialog for help |
| **Rebound** (`kkondaurov/rebound`) | Browser synth panel + Blood/Rust comparison views; warm ink/orange panel | Pair a live instrument panel with side-by-side comparison evidence |
| **First Blood** (`southpolesteve/first-blood`) | Tiny Worker-hosted dark HTML form/metrics page | Good minimal single-purpose worker demo; not a template for an application |
| **blood-earcut / bloodvh** (`lassenordahl`) | Interactive WASM site viewers (canvas/browser demos) with docs pages | Library demos can be live visualizers, not static screenshots |
| **Blood Native** (`erkamyaman/blood-native`) | **Android + iOS** UI framework using React Native Fabric; Tour/Pint/News examples: bold display type, restrained red/black/cream, native lists/sheets/switches/fields | The only explicit Android app project in awesome-blood; see §1.4 |

### 1.3 Adjacent native apps (not web/Android, but useful craft)

| Project | Pattern | Lesson |
|---|---|---|
| **Blood Glass** (`cmdr-chara/blood-glass`) | macOS native app drawing Liquid Glass; control gallery; keyboard + VoiceOver; pixel comparisons against macOS | Strong platform-feel and keyboard/a11y testing culture; glass is expensive and needs pixel validation |
| **Systole** (`GabrielCoelhoCruz/systole`) | Native macOS music player, huge crisp album art, dark neutral surfaces, red accent, dense sidebar, menu-bar mini player | Cover/art-forward library; compact player + full window; keyboard/multi-select management |
| **Napkin** (`inxilpro/napkin`) | macOS notepad calculator: dark code-like text, colored syntax, right answer column, line gutter, folding | Two-column “input + computed readout”; live updating in place; copy results as cards/Markdown |
| **totem** (`neiii/blood-totem`) | Native window audio controls: 13 inputs / 31 readouts, dark modular tiles, bright signal readouts | Dense instrument panel pattern if Redspine adds audio/readout-rich tools |

### 1.4 Android / mobile UI — Blood Native

`erkamyaman/blood-native` is the standout mobile project (Blood + React Native Fabric, no React in the render path). Its `docs/GUIDE.md` and `examples/tour` show a style system Redspine's Android app can directly borrow:

- **Semantic `Look` tokens:** each example declares a `Look` struct with `paper, ink, soft, line, blood, deep, gold…` computed for light/dark from `v.env.dark`; widgets receive `look` and helper styles (button, heading, card). No hard-coded colors scattered across screens.
- **Platform-native primitives:** navigation stack/screens with swipe back, native sheets (`presentation: .Sheet`), fields, switches, alerts, haptics, safe edges, keyboard insets. Avoid rebuilding platform chrome unless it buys something.
- **Responsive/safe layout:** uses `v.env.top/bottom/width/height`, `padding_bottom = v.env.bottom + 12`, absolute layout only for explicitly positioned layers; lists are virtualized (`v.list` only creates visible rows).
- **Motion:** springs from `native.SMOOTH/SNAPPY/BOUNCY` or custom `Motion { stiffness, damping }`; press scale/opacity feedback; `reduce_motion` jumps to final state.
- **Typography:** large display font (Anton) for screen titles and big numbers, monospace for code/figures, body system font; tabular numerals for changing numbers.
- **Accessibility:** explicit `v.role`, `v.label`, `cmds.haptic`, focus states, screen-reader-friendly controls; test harness can tap by stable key and inspect text.
- **Example apps:** `pint` (rounds/gifts, warm red/cream light+dark), `news`, `speed`, `bench` (performance comparison with 500/10k rows).

---

## 2. Cross-cutting design patterns that matter for Redspine

### 2.1 “Workbench” layout, not a flat page of cards
The strongest UIs are arranged around a primary object:
```
[ top bar / context / transport ]
[ navigation or list ] [ canvas / main object ] [ inspector or details ]
[ timeline / status / readout strip ]
```
Seen in Lode, Folio, Etch, Hearth, Ridgeline, Rivet, Shuttle, Groove, Soundloom, Optic, Galley, BloodMesh, React Compiler playground, Fulcrum, Farad.

**For Redspine:** treat the library as a workbench: left = libraries/shelves/auto facets, center = cover-first books, right = selected book/preview context (optional/collapsible), bottom/status = counts, sync, active filters. Work detail/import/jobs can use the same frame with different inspectors instead of wholly different visual languages.

### 2.2 Content-derived palettes beat one generic theme
Every OneNoted app has its own small, coherent palette derived from its domain: pine/cream for spreadsheets, PCB red/blue/cyan for circuits, sand/sea for maps, amber/teal for audio, warm orange for calendar. QR is black/cyan; dropet is pixel crimson/teal; Bonky is navy/mint/crimson.

**For Redspine:** keep the existing warm-dark/wine/cream identity but make it explicit and delicate: warm charcoal tiers, cream/paper text, one wine-red signal, semantic amber/rose/green only for state. Avoid mechanical dark-theme inversion; derive book-detail accents from cover palettes while keeping chrome neutral.

### 2.3 One accent, flat tonal tiers, hairline edges
Crypt's `Strata × Detent` is the clearest system:
- 4 tonal tiers (canvas → tray → float → sheet) with hairline edges;
- wells are recessed, keys are raised with tiny shadow/specular, rows are cursor-lift;
- one accent marks unread, focus, links, selection only; no gradients/glows;
- QR similarly declares “The One Signal Rule” (cyan only for wordmark/selection/primary/focus, never body copy/background wash);
- BloodMesh and QR have removed or limited glow/translucency; glass is used over imagery, not reading text.

**For Redspine:** normalize surfaces (currently many arbitrary dark cards/gradients). Reserve wine red for selection/primary/focus; use subtle shadows and 1px borders for structure; avoid decorative gradients/blur on content text. Let book covers supply the color.

### 2.4 Density with hierarchy, tabular readouts
Workbench apps feel professional because they combine small type, tight spacing, and clear focus:
- 12–15px body/labels, 16–26px headings, occasional huge display type for the main subject/answer;
- monospace only for code/data/IDs; tabular numerals for changing metrics;
- top bars/status strips include actual measurements (QR contrast ratios/size/version; BloodMesh grid match/shape count; React parity/timing; Galley page/time set; Shuttle progress; Hearth addresses; Lode line counts).

**For Redspine:** show real state as readouts: `1,248 works · 86 reading · 4 shelves`, rating `4.4 ★ (1,200 ratings) · Goodreads`, job bytes/ETA, sync queue, metadata claim confidence/source. Use tabular numbers and a consistent status strip; avoid vague “Synced OK” where counts/ages help.

### 2.5 Keyboard-first and command surfaces
- Crypt: cursor always exists, J/K list movement, Enter opens, Esc backs out, command palette (⌘K) lists commands + mail, shortcut hints as keycaps.
- BloodMesh: keys F, 1–5 switch modes; React compiler has tabs/controls; Santa/Blood Glass show shortcut help; QR/Lode/Folio expose keyboard hints in UI.
- `<dialog>`/`<kbd>` and real focus-visible styles appear across the stronger projects.

**For Redspine:** add a command palette for jump-to-book / switch library / apply filter / open devices/jobs; `/` search, `j/k` move selection, `Enter` open, `Esc` back, `?` shortcuts; show key hints in tooltips/menus. Keep touch/mouse parity.

### 2.6 Unified notices, inline errors, undo
Crypt puts all transient feedback into one notice system (short message + optional single action + countdown bar; no layout shift; inline field errors stay near the field; history/undo). QR shows measured warnings inline and one status pill; OneNoted errors appear next to the action.

**For Redspine:** replace scattered `catalog_notice`/`error` banners with a single toast/notice rail (Undo for delete, remove from shelf, metadata lock, rating change, import reject), preserve action context, announce via `aria-live`; keep validation errors at the field.

### 2.7 Responsive/touch behavior is designed, not an afterthought
- Venna collapses 240px sidebar to `<details>` under 760px and uses safe-area padding.
- QR has a fixed mobile quick-action bar with `env(safe-area-inset-bottom)` and hides secondary ratios under 480px.
- Santa vs Everybody switches to joystick/touch buttons under `pointer: coarse`; hides keyboard hints.
- React Compiler stacks 3 panes under 960px; OneNoted grids use `auto-fit/minmax()`; Folio uses container units for columns.
- Touch targets in QR are 42–44px; dropet/Santa show explicit large action bars.

**For Redspine:** define breakpoints and mobile-specific actions (sticky bottom bar for Search/Filters/Add, sheets for shelves/filters/details), respect safe areas, use 44px minimum targets, maintain intrinsic grid sizing; don't shrink desktop workbench panes into unreadable columns.

### 2.8 Motion: purposeful, short, interruptible
- Crypt: 80–200ms; press gives 4% and returns; sheets/splits slide without bounce; reduce-motion turns travel/scale into cuts.
- Blood Native: spring tokens; reduce-motion jumps to end.
- QR: one decorative scan line, removed under reduced motion.
- BloodMesh/animated demos use motion for feedback, not decoration.

**For Redspine:** use 120–200ms ease for hovers/panels, spring only for sheets/cards you directly manipulate, press feedback on cards/buttons, and honor `prefers-reduced-motion`. Keep the reader chrome/scroll motion we just optimized (note 10) lean.

### 2.9 Accessibility and testability as design requirements
- QR's `DESIGN.md` includes contrast ratios, focus ring, native radio/file/color inputs, labelled icon buttons, `role="img"`, polite live region, reduced motion.
- Crypt/OneNoted CSS consistently uses `:focus-visible`, `prefers-reduced-motion`, semantic buttons/forms, `aria-*`.
- Blood Glass compares rendered pixels with macOS; Blood Native has a test harness that taps stable keys and asserts text; OneNoted apps ship Playwright/screenshot evidence.
- Blood Native exposes `v.role`/`v.label`; Android examples include list virtualization and state tests.

**For Redspine:** add a short visual QA checklist/detector to verification: contrast of text/controls, focus-visible presence, reduced-motion behavior, 44px touch targets, no clipped labels at 200% zoom, keyboard-only flows, aria names on icon buttons. Capture screenshots per key screen as evidence (existing real-smoke is a start).

### 2.10 Marketing/docs pages can be interactive demonstrations
OneNoted pages are not generic hero+features: each has a live interactive hero or app screenshot in its subject palette, tight display typography, real metrics, and mini theory sections. QR embeds the actual studio; Lode embeds an interactive history canvas; Galley previews typeset pages. Redspine's README/preview could similarly show the real catalog/shelf/reader with working sample data rather than static mockups.

---

## 3. What Redspine should adopt next (prioritized)

### P0 — consistency and identity
1. **Write `docs/design/09-visual-system.md`** (or similar): warm-dark palette with 4 tonal tiers, semantic status colors, one wine accent, type scale, spacing/radius/focus/contrast rules, named rules (“one accent”, “readout numbers tabular”, “no glow over content”). Keep it as the review checklist for future UI changes.
2. **Apply tonal surface hierarchy** across WebView + Android: define canvas/tray/card/float/input tones once and reuse; remove ad-hoc gradients/shadows that don't carry hierarchy.
3. **Audit one primary action per view** (QR rule): Add book, Save, Approve, Download, Open, etc. Secondary actions should be quiet borders/ghosts.

### P1 — library workbench UX
4. **Sidebar/rail structure:** Libraries → Shelves → Auto facets (Authors/Series/Genres) with counts; collapse/expand; active filter state visible and clearable; on mobile move to bottom sheet/chip row.
5. **Selected-book inspector:** in catalog, selecting a card could show a right inspector (or slide-over on narrower widths) with cover, title, author, series, rating + source, reading status/progress, shelf membership, and quick actions; Enter opens full detail. This reduces round trips and matches Lode/Rivet/Fulcrum.
6. **Command palette + shortcuts:** `⌘K` jump/commands, `/` search, `f` filters, `j/k` move, `Enter` open, `Esc` clear/back, `?` shortcut sheet. Show key hints in context.
7. **Global notice/undo rail:** unify notices, action feedback and toasts; add Undo for destructive/membership/metadata/lock actions; live region for screen readers.
8. **Work detail tabs:** organize as Overview / Reading / Copies / Metadata with a sticky action bar; metadata provenance panel can borrow Lode/Hearth “current + alternatives + confidence” layout and QR's measured status pills.
9. **Imports/Jobs/Acquisition pipeline:** one workbench with queue list + detail preview + status/filter tabs; show bytes, progress, attempt count, timings, last error inline. Avoid separate card grids for related pipeline data.

### P1 — Android
10. **Adopt Blood Native's token pattern manually in `app.blood`:** a `Look` struct for light/dark (paper, ink, soft, line, blood/deep, gold, semantic), passed to card/section helpers; keep the current red/cream brand but add a tuned light mode.
11. **Native-feeling sheets and navigation:** filter/shelf picker as modal bottom sheet; work detail with back gesture/title; clear back/parent behavior; keyboard/insets/safe-area handling; use platform haptics on shelf/rating/status actions.
12. **Touch density:** 44–48dp targets, bottom quick-action bar, avoid hover-only menus, virtualized reader/catalog lists, tabular numbers, visible skeleton/progress only when meaningful.

### P2 — polish and validation
13. **Cover-derived accents:** optional subtle hero gradient/edge from cover colors on selected book cards/detail; keep navigation/list chrome neutral. Do not introduce rainbow label chips (Crypt's warning).
14. **Motion tokens:** standardize 120/160/200ms durations, press feedback, panel spring; verify `prefers-reduced-motion` on Web and `v.env.reduce_motion` on Android.
15. **Visual QA harness:** screenshot library/detail/imports/jobs/options at desktop+mobile, light/dark (once added), keyboard focus, 200% zoom; automated contrast/focus/target checks inspired by QR and Blood Glass; keep existing real-browser smoke.

---

## 4. Things to avoid (lessons from the survey)

- **Do not turn a consumer library into an IDE.** Dense workbenches are great for metadata/jobs/imports; the catalog should stay warm, cover-forward and calm.
- **Do not overuse glass/blur/glow.** BloodMesh/QR deliberately limit or remove haze; Crypt forbids gradients/glow in its core UI. Reserve translucency for overlays/HUDs over imagery, never behind book text or form controls.
- **Do not add multiple competing accent colors.** Color should mean something: wine = action/selection, green/amber/red = state, category colors only in labeled data views (Soundloom/Groove).
- **Do not make essential actions hover-only or keyboard-only.** Every hover shortcut needs touch/menu equivalent; every mouse action needs keyboard focus path.
- **Do not hide measured state.** If a score/rating/sync/job/backup depends on counts or sources, show the number/source or explain it (QR “Say what is checked”; Lode/Hearth/React status strips).
- **Do not use a generic Tailwind-style theme.** The best projects are recognizable from palette + layout + type, matched to their subject. Redspine's books/warm paper/wine/shelf-spine vocabulary already has a strong possible identity; make it systematic.

---

## 5. Quick visual reference (local audit copies)

During the survey, screenshots were collected into contact sheets (not committed): cataloged with the repo names above. The strongest single references to bring into design reviews are:

1. `anomalyco/crypt` — `docs/style.md` + `web/src/styles/{tokens,skins,app}.css`
2. `Den1zzDev/qr.den1zz.dev` — `DESIGN.md`, `PRODUCT.md`, `packages/qr-frontend/web/style.css`
3. `OneNoted/blood-lode` — `ui/style.css`, `site/style.css`; plus Lode/Rivet/Galley screenshots
4. `saahiyo/BloodMesh` — `studio.html` and `README.md`
5. `saadel/blood-react-compiler` — `playground/index.html`
6. `erkamyaman/blood-native` — `docs/GUIDE.md`, `examples/tour/src/{look,style,home,sheets,springs,lists}.blood`
7. `turdutra/venna` — `ui.blood` CSS/layout and responsive rules
