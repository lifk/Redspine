# 02 — Android ebook readers and reader toolkits

> **Post-decision note (2026-12-22):** after this survey the owner directed Rust + Rune for the Android app. Readium is therefore no longer the chosen engine; see [06-rune-platform](06-rune-platform.md) and design doc 05. The reader UX comparison, Readium locator/progress findings and PDF caveats remain useful evidence.

**Checked:** 2026-12-22. Readium evidence is against latest stable **Kotlin Toolkit 3.4.0** (released 2026-09-11) and the `develop` docs/source at check time [R1][R2].
**Tags:** [verified] = official docs, source, release notes or vendor help page read directly; [vendor claim] = published by the maker but not hands-on tested here; [inference] = our judgement.
**Method / limits:** desk research only. No APK profiling, device accessibility testing, or independent benchmark was run; performance and UX comparisons below are therefore qualitative.

## 1. Scope

In scope: Android reader engines we could build on or study (Readium Kotlin, Foliate-js, platform PDF, full OSS app codebases); open-source Android readers as UX/implementation references (Anx Reader, Book's Story, Librera, KOReader, Readest, Readium Test App); commercial UX benchmarks (ReadEra, Moon+ Reader, Kindle for Android, Google Play Books, PocketBook Reader); Android platform constraints for PDF, file access and large libraries.
Out of scope: iOS/desktop clients, DRM/LCP storefronts, acquisition, AI features, and a Redspine architecture (see other research notes).

## 2. Reader engine options

| Option | License | Formats / rendering | Maturity (Dec 2026) | Main risk |
|---|---|---|---|---|
| **Readium Kotlin Toolkit 3.4.0** | BSD-3-Clause [R23] | EPUB 2/3 (reflow + fixed layout) and PDF via pluggable adapters; audiobooks; Divina/CBZ partial, CBR not planned. EPUB renders in WebView; PDF/image/audio navigators are Android Fragments/objects [R1][R5] | Active; 3.4.0 is latest tag. minSdk **24**, compileSdk **37**; Kotlin 2.4.20 and Gradle 9.7.0 apply when integrating as a submodule. OPDS 1.2/2.0 and LCP implemented [R1][R2] | A toolkit, not an app. PDF search/highlights/TTS are not implemented; PDFium backend is unmaintained; minor releases may break APIs; Compose EPUB navigators are alpha [R1][R2][R7][R9] |
| **Foliate-js inside a WebView** | MIT [A11] | EPUB, MOBI/KF8 (AZW3), FB2, CBZ; PDF experimental via PDF.js; paginator + fixed-layout renderers, search, overlays, CFI [A11] | Powers Foliate releases and is vendored by Anx Reader [A1][A2]; Readest is a Foliate-derived rewrite [A12]. Library README itself says it is "not stable" [A11] | You own the Kotlin/JS bridge, local asset serving and WebView performance; API can change at any time; PDF path is experimental |
| **Android `PdfRenderer` (+ Jetpack PDF wrapper)** | Platform API | PDF only | Android 15 added password-protected rendering, annotations, form editing, search and text selection; `PdfRendererPreV` exposes the API back to API 30 [P1][P2] | No EPUB. Needs a Readium adapter or separate PDF screen; API 24–29 need a fallback; feature support varies by OS level |
| **Full OSS app codebases (Librera, KOReader)** | GPL-3.0-or-later (Librera); AGPL-3.0 (KOReader) [A7][A9] | Very broad: PDF, EPUB, MOBI, DjVu, CBZ/CBR, FB2 and more [A6][A9] | Deep feature sets, years of edge-case fixes; still actively tagged (KOReader v2026.07.x in git refs) [A6][A9] | Copyleft is a distribution constraint; not libraries; legacy UI stacks and app-specific data formats |
| **Custom Compose reader (Book's Story pattern)** | App GPL-3.0; deps vary [A3][A5] | Own parser/renderer; 7 formats; PDF text extracted with PDFBox and rendered as text, not page-faithful [A5][A13] | Single-maintainer app, v1.8.0 [A3][A4] | Rebuilds rendering, anchors, selection, search, TTS and PDF fidelity; high long-term cost |

**Takeaway:** Readium Kotlin is the only option here that is a maintained, permissively licensed Android library with EPUB + fixed-layout + PDF + annotations + TTS primitives under one publication/locator model. Its gaps are concentrated in PDF richness and in everything above the view layer.

## 3. Readium Kotlin 3.4.0 deep-dive [verified unless noted]

### What it gives us

- **Opening and metadata.** `AssetRetriever` + `PublicationOpener` open files, `content://` URIs and HTTP URLs; `DefaultPublicationParser` handles bundled formats; publication gives metadata, reading order, TOC, cover, accessibility metadata and positions [R1][R13].
- **Navigators.** `EpubNavigatorFragment` (EPUB reflow + fixed layout), `PdfNavigatorFragment` (PDF/FXL package with PDFium or PSPDFKit adapter), `ImageNavigatorFragment` (Divina/CBZ), `AudioNavigator`, and standalone `TtsNavigator` [R5][R8][R1].
- **EPUB preferences.** `EpubPreferences` covers font family/size/weight, line height, letter/word/paragraph spacing, margins, alignment, indents, hyphenation, publisher styles, scroll vs paginated, columns/spreads, themes (Light/Dark/Sepia plus explicit text/background colors), image filter, text normalization, vertical text and reading progression. Preferences can be queried through an editor, serialized to JSON and filtered per-book vs shared [R6]. The settings API is still marked experimental [R6].
- **Annotations and selection.** `SelectableNavigator.currentSelection()` returns selected text plus a locator; `DecorableNavigator` renders highlight/underline/custom decoration templates by locator and reports taps on decorations. `EpubNavigatorFragment.Configuration.selectionActionModeCallback` lets the app add its own selection-menu actions [R5][R17][R20].
- **Search.** `SearchService.search()` returns a paged `SearchIterator`; options include case/diacritic sensitivity, whole word, exact, language and regex. EPUB reflow and fixed layout are supported; the API is `@ExperimentalReadiumApi` [R1][R21][R25]. The related content-extraction service used for indexing/TTS is also marked experimental and incomplete [R11].
- **TTS.** `AndroidTtsNavigatorFactory` / `TtsNavigator` run on Android TTS independently of the visual reader (background playback); preferences cover language, pitch, speed and voices. The visual navigator and TTS navigator can be kept in sync through locators, highlighting the current utterance and auto-turning pages [R10]. TTS is supported for EPUB reflow/FXL, not PDF [R1].
- **OPDS and accessibility metadata.** OPDS Catalog 1.2 and 2.0 are supported; Authentication for OPDS is planned. Readium renders W3C accessibility-metadata display-guide statements, not a screen-reader UI [R1][R12].
- **Reference integration.** The in-repo **Test App** demonstrates bookshelf, EPUB/PDF/image readers, search, bookmarks, highlights with notes, preferences, TTS and OPDS catalogs; treat it as the canonical wiring example, not a shippable product [R25].

### What we must build ourselves

- Library/catalog, import/share-intent handling, offline file storage, cover/thumbnail pipeline, indexing and large-library performance.
- All reader chrome: top/bottom bars, progress/page indicator, TOC, bookmarks, search results UI, highlight/note popups, annotation list and export, reading stats.
- Persistence and sync for reading position, annotations, bookmarks, settings and read-state; none of this is stored by the toolkit ("Navigators don't store any data permanently") [R5].
- Dictionary/translation and sharing UX (the toolkit offers selection hooks, not providers).
- **Read/unread per page or locator**, and any PDF search/highlight/note/TTS capability (see below).
- TalkBack/keyboard/font-scale accessibility work on top of WebView and PDF views.

### Progress and locator mechanics

1. **`Locator` is the portable address.** Fields: `href`, `mediaType`, optional `title`; `locations` with `fragments`, `progression` (within resource), `position` (1-based in publication), `totalProgression`, and free-form `otherLocations`; and `text` with `highlight`, `before`, `after`. It is JSON-serializable and is the intended carrier for last position, bookmarks, highlights and search results [R14][R5]. v3 uses valid URL HREFs; locators stored by Readium 2 need migration via `Url.fromLegacyHref()` / `Locator.fromLegacyJSON()` [R4].
2. **Navigators only emit `currentLocator`.** Observe `currentLocator` (a `StateFlow`), persist the JSON yourself, and pass a saved locator back as `initialLocator` or `go(locator)` [R5]. There is no callback or model for "pages the user actually read".
3. **Positions are not screen pages.** Readium explicitly avoids "pages" for reflowable books. Reflowable EPUB positions are synthetic chunks of **1024 bytes of archive entry length** (the historical Adobe RMSDK strategy), fixed-layout resources get one position per spine item, and PDF gets one position per page with `fragments = ["page=N"]` [R15][R16][R5]. A position can span or split rendered pages, so "position 42" is stable across devices but is not "the 42nd screen page" [inference].
4. **EPUB `currentLocator` is coarse.** `EpubNavigatorFragment` builds it from the current resource HREF, the WebView's fractional `progression` in that resource, and the nearest position locator (`ceil(progression * (positions.size - 1))`); it does not carry a DOM range or CFI [R17]. PDF locators are page-exact (`page=N`), and 3.4.0 fixed an off-by-one page reporting bug [R3][R16].
5. **Layout changes re-anchor, not re-flow the locator.** Changing progression, spread, scroll mode, language or vertical text invalidates the pager, which then calls `go(currentLocator)`; font-size changes are applied live through Readium CSS or WebView `textZoom` [R17][R18]. This preserves the reading position reasonably when font or screen changes, but the rendered page number around that locator will change [inference].
6. **Highlight anchors are text-quote based in the legacy EPUB navigator.** `currentSelection()` returns `currentLocator.copy(text = highlight/before/after)` — no character offset, CFI or DOM range [R17]. When drawing a decoration, the JS layer resolves the range with Hypothesis `TextQuoteAnchor` over `document.body` (or a `cssSelector` if one is present in the locator), using the text quote plus surrounding context [R19]. This tolerates reflow, but repeated phrases and heavily edited/duplicated passages are ambiguity risks [inference]; test it.
7. **Implication for "skipping to the end must not mark earlier pages read".** The toolkit reports only where the reader *is*, so a jump to 90% simply makes `currentLocator` the 90% location. If the app stores read-state as "highest position reached" (or derives it from `totalProgression`), earlier pages become falsely read. Read-state must be recorded as the set/union of locations the reader actually displayed or visited, independent of current position [inference]. Readium's API offers no shortcut for this.

### PDF caveats

- **Adapter status.** Readium ships a free **PDFium** adapter over PdfiumAndroid/AndroidPdfViewer and a commercial **PSPDFKit** adapter, plus an interface for custom engines [R8]. The PDFium adapter README calls PdfiumAndroid **unmaintained** and says LCP-protected PDFs are memory-bound, failing around a **~40 MB** `.lcpdf` in practice [R9].
- **Feature gap.** Readium's matrix lists PDF search, highlighting/Decoration API and TTS as 👀 (wanted, not implemented); pagination, scrolling, RTL and PDF display work [R1]. PDF highlights/notes/search/TTS must come from another engine or app code.
- **3.4.0 behavior changes.** PDFium now defaults to **horizontal paginated** layout; `scroll = true` restores continuous scrolling. `PdfiumPreferences` supports fit (CONTAIN/WIDTH), page spacing, reading progression, scroll and scroll axis [R3][R22]. Persisted PDF locators/bookmarks from earlier PDFium versions are one page too high and must be migrated with `Publication.migrateLegacyPdfiumLocator()` [R3][R4].
- **Other limits.** A historic 2.0.0-beta.1 note in the migration guide says `PdfNavigatorFragment` is not compatible with display cutouts because of the underlying PDF viewer [R4]; that note predates 3.x and we did not verify whether it still holds — test on a cutout device. PDF is fixed-layout: tables/figures need fit-width or zoom/pan rather than reflow (Google Play Books' "Original pages" model is the commercial analogue [C11]).

## 4. Reader apps comparison and UX lessons

### Open-source readers worth studying

| App | Stack / license | Formats | Sync | What to borrow / avoid |
|---|---|---|---|---|
| **Anx Reader** | Flutter; foliate-js served from a local HTTP server into WebView, vendored PDF.js; MIT [A1][A2] | EPUB, MOBI, AZW3, FB2, TXT, PDF [A1] | WebDAV for books, notes and progress [vendor claim: A1] | **Borrow:** notes workspace with TXT/Markdown/CSV export, reading-time stats/heatmap, TTS voice/speed/tone/sleep timer, cloud download-on-demand. **Avoid:** broad AI/translation/full-book-translation scope creep; Flutter + local server + WebView complexity |
| **Book's Story** | Kotlin/Jetpack Compose; own parsers/renderer (PDFBox for PDF text, Jsoup); no Readium; GPL-3.0 [A3][A5] | EPUB, PDF, FB2, TXT, HTML/HTM, MD [A4] | None documented in README [A3] | **Borrow:** Material You polish, SAF-based import, custom library categories, checkpoints. **Avoid:** choosing a custom engine when PDF fidelity and rich annotations/search/TTS matter; README says code contributions are not accepted [A3] |
| **Librera Reader** | Native Android; MuPDF-based F-Droid build, plus WebView/PDFium LibreraW/LibreraX line; GPL-3.0-or-later [A6][A7] | PDF, EPUB/EPUB3, MOBI, DjVu, FB2, TXT, RTF, AZW/AZW3, HTML, CBZ/CBR, DOC/DOCX, OPDS [A6][A7] | Google Drive sync of profiles, progress, bookmarks and settings (Premium); vendor FAQ admits it is experimental and "can drop off" [A8] | **Borrow:** offline dictionaries, TTS with page-wise MP3/WAV recording, auto-scroll "Musician's mode", RSVP, folder auto-scan, annotation/EPUB3 TOC support. **Avoid:** enormous settings surface and brittle third-party sync |
| **KOReader** | Lua application; AGPL-3.0 [A9] | PDF, DjVu, CBT/CBZ, EPUB, FB2, MOBI, DOC, RTF, HTML, CHM, TXT; scanned PDF/DjVu reflow via K2pdfopt; ZIP [A9] | "Progress sync" plugin between KOReader devices [vendor claim: A10] | **Borrow:** plugin architecture, dictionaries/Wikipedia/translation, reading statistics, PDF highlight import/export and OCR hooks, gesture/keyboard power. **Avoid:** e-ink-dense menus and gesture learning curve; AGPL; Lua ecosystem |
| **Readest** | Tauri v2 + Next.js/web stack; AGPL-3.0 [A12] | EPUB, PDF, MOBI, KF8 (AZW3), FB2, CBZ, TXT, HTML, MD [vendor claim: A12] | Cross-platform sync; KOReader Sync; read-along narration [vendor claim: A12] | **Borrow:** scroll/paginated toggle, parallel read, Yomitan/RDICT dictionaries, TTS/read-along, KOReader interop, explicit accessibility claim incl. TalkBack. **Avoid:** AGPL and heavy web-shell; claims were not hands-on tested here |

**Reference sample:** the **Readium Test App** is the best code-level example of wiring navigators, preferences, search paging, bookmarks, highlights with notes, TTS and OPDS; its UI is utilitarian and not a design benchmark [R25]. Palace Project, a large library-reading app, maintains its own Readium 2 wrapper (`android-r2`), a reminder that production apps often wrap or replace the navigator [R26].

### Commercial benchmarks (UX ideas only) [vendor claim unless noted]

| App | Page / layout behaviour | Typography and themes | Annotations, lookup, TTS | Sync / export | Useful idea / caution |
|---|---|---|---|---|---|
| **ReadEra** | Horizontal or vertical page flipping; progress line plus page pointer; page count and chapter page count; PDF/DjVu zoom, crop and margins; current page auto-saved even if the file is moved/deleted [C3] | Font size, type, boldness, line spacing, alignment, indents and hyphenation; user fonts (Premium); day/night/sepia/twilight/console modes; brightness below system minimum; left-edge brightness gesture [C3][C4] | Bookmarks, quotes, notes and page history in one place; translate/define through installed dictionary/translator apps; footnotes at page bottom for several formats; "All quotes" across books (Premium) [C3][C4] | Google Drive sync of books, documents, progress, bookmarks and quotes (Premium); page thumbnails (Premium) [C4] | Borrow corner-tap theme switching, sub-system brightness and resilience to moved files. Avoid Drive-centric lock-in |
| **Moon+ Reader** | Touch, volume, camera, search or back keys for paging; 24 actions over 15 events; 5 auto-scroll modes; real page-turn effect with 5 flip animations [C1] | 10+ themes incl. day/night; line spacing, font scale, bold/italic, shadows, alpha colors; justification and hyphenation; brightness gesture [C1] | Highlights, notes, bookmarks; offline or online dictionaries; translation; share; TTS ("shake to speak", Pro); PDF annotations and TTS in Pro [C1][C2] | Dropbox/WebDAV sync of position, bookmarks, highlights and notes; upload on pause, check on resume, annotations sync afterwards; whole backup or single-book export [C2] | Borrow optional auto-scroll and explicit sync triggers. Caution: huge, undiscoverable option surface |
| **Kindle (Android)** | Swipe pages or continuous vertical scrolling; margin adjustment, alignment, orientation lock [C6] | Font size/type (incl. OpenDyslexic), spacing, page color (white/sepia/light green/black), Dark mode; custom themes and Compact/Standard/Large/Low Vision presets [C6] | Assistive Reader TTS with real-time text highlighting; Reading Ruler; Word Wise inline definitions (Android) [C6] | Kindle ecosystem; export not assessed in the page visited | Borrow low-vision presets, reading ruler and visible TTS highlighting. Presets should remain editable, not modal |
| **Google Play Books** | "Original pages" fixed layout vs "Flowing text" where offered; swipe or bottom slider; page thumbnails on progress bar; 1- or 2-page layout [C10][C11] | Font style/size, line spacing, alignment; Light/Sepia/Dark; brightness slider; Reading Night Light [C10] | Bookmark by tapping top-right; highlight with blue sliders and colors; notes; define/translate/search selection; all notes under Contents [C7] | Uploaded EPUB/PDF sync across devices; notes saved to a book-specific Google Drive doc; desktop export of annotation subsets by collection or highlight color; Takeout [C8][C9] | Borrow clear fixed-vs-flowing model, visible page thumbnails and real export. Caution: Drive coupling |
| **PocketBook Reader** | Personal settings; resumes "the same page" across phone and e-reader; page-control details not documented on the page visited [C5] | Font size, scale, text/background colors, margins [C5] | TTS; integrated dictionaries; MP3/M4B audiobooks [C5] | Sync of reading position, books and libraries across devices; OPDS catalogs; Adobe DRM [C5] | Borrow first-class TTS + dictionaries + OPDS. Little public UX detail; evaluate by hands-on trial |

### Mechanics that decide whether the reader feels right

| Mechanic | Evidence | Consequence for a high-quality reader [inference unless tagged] |
|---|---|---|
| **Pagination vs continuous scroll** | Readium EPUB supports both via `scroll`; PDFium defaults to paginated in 3.4.0 with `scroll=true` optional [R3][R6][R22]. Kindle, ReadEra, Moon+ and Readest all offer scrolling and/or multiple paging styles [C1][C3][C6][A12] | Offer paginated reading for narrative books and scroll as an option; in scroll mode disable edge taps/swipes that change resources so gestures do not fight the scroll; keep flip animations optional and fast |
| **Reflowable EPUB vs fixed-layout PDF** | Play Books exposes "Flowing text" vs "Original pages"; Readium models PDF as fixed pages with page locators; Readium's EPUB navigators handle both reflow and FXL [R1][R5][C11] | Do not promise font/typography controls for PDF beyond fit/zoom/page-spacing; make the mode visible in the UI so users understand why some controls disappear |
| **Page mapping when font/screen changes** | Reflow positions are static 1 KB chunks, not screen pages [R15]; Readium re-anchors on pager invalidation, and font changes re-layout live [R17][R18] | Never sync or store "page 37" for EPUB as the primary position. Sync a locator/progression plus text context; display page numbers only as a derived, approximate indicator ("position 37 of 420") or recompute from rendered pages |
| **Annotation anchors** | Legacy EPUB highlights resolve by text quote + before/after context [R17][R19]; PDF locators are page-based [R16]; Anx passes CFI to foliate-js [A2] | Store both the structural locator and the quoted text/context; verify repeated phrases, headings, footnotes, multi-paragraph selections and reflow after font change. Export should include chapter/title and context, not just bare highlights |
| **Images, tables, links** | Readium 3.4.0 adds experimental `TapEvent.targetElement` so EPUB image taps can open a viewer [R3]; selection menu is customizable [R17]; PDF is fixed-page [R16] | Test image-heavy and table-heavy EPUBs, footnotes/backlinks and external links early. PDF tables/figures need zoom/pan or fit-width; decide whether landscape is a first-class mode |
| **Night, sepia, OLED** | Readium presets Light/Dark/Sepia plus custom text/background colors and image filters [R6]; Play Books, Kindle, ReadEra and Moon+ all expose theme/color/brightness controls or gestures [C3][C6][C10] | Support light/sepia/dark with user-adjustable text/background and an optional true-black OLED background. Custom image darkening/inversion can distort illustrations, so make it opt-in per preference [inference]. In-reader brightness that can go below system level was specifically praised by ReadEra's feature list [C3] |
| **Accessibility** | FXL EPUB forces WebView `textZoom=100` because Android's system font scale breaks fixed layouts [R27]; reflow can use Readium CSS or `textZoom` (the latter does not adjust page width for poor books) [R17][R18]. The toolkit helps display accessibility metadata; it does not provide screen-reader behaviour for publication content [R12] | Make system font scaling safe for reflow, keep fixed layout zoomable, give every custom control a content description and test with TalkBack/Switch Access on a real device. Treat WebView and PDF TalkBack behaviour as unproven until spiked |
| **Import, share, offline storage** | SAF grants persistable URI access; Readium accepts `content://`, file and HTTP [R13][P3]. Anx downloads on demand [A1]; Book's Story imports via SAF [A4] | Support Open-with/Share-in (EPUB/PDF/CBZ), SAF folder/file picker and persistable permissions; copy imported files into app-private storage for reliable offline access and sync [inference]. Do not depend on a temporary `content://` grant for reading state |
| **Large libraries** | ReadEra claims testing against 500,000+ books [vendor claim: C3]; no engine in this review supplies library indexing or cover caching | Keep the library layer (DB, thumbnails, search, sync) independent of the reader engine. Measure cold start, import and shelf scroll with thousands of rows; do not let Readium publication parsing run for every visible shelf cell |

## 5. Recommended stack, fallbacks and spikes

### Recommendation

1. **Primary engine for v1: Readium Kotlin 3.4.x (pin an exact version), native Kotlin app.** Use **`EpubNavigatorFragment`** (not the alpha Compose Web Navigators) for EPUB reflow/FXL; wrap it in Compose `AndroidView` or host it in a Fragment and budget for process-death/lifecycle handling [R5][R7]. This is the lowest-risk path to robust EPUB rendering, preferences, selection, decorations, search and TTS.
2. **EPUB feature set in v1:** paginated + optional continuous scroll, Light/Sepia/Dark + custom colors, font size/family/line height/margins, TOC, bookmarks, highlights with notes, in-book search, TTS with utterance highlight. Use the **Readium Test App** as integration reference [R25].
3. **PDF in v1:** `PdfNavigatorFragment` + PDFium adapter for page-faithful rendering, fit-width/fit-page, optional scroll and page-exact locators (`page=N`). Ship PDF **without** promising in-PDF search/highlights/TTS initially, or clearly label those limitations; adding them requires a second PDF text/annotation layer [R1][R9][R16].
4. **Comics later:** use `ImageNavigatorFragment` for CBZ/Divina, but treat it as partial/beta; CBR is explicitly not planned by Readium, so conversion or a different comic engine would be required if CBR becomes a must [R1].
5. **Locator-first sync and explicit read-state.** Persist and sync full locator JSON + text context + bookmarks/annotations; compute display progress from `totalProgression`/positions, never as the source of truth. Record read pages/positions as visited intervals and prove that jumping to the end or moving the progress slider does not add skipped ranges [inference].
6. **Fallbacks:** keep the server API independent of Readium and optionally expose OPDS 1.2/2.0 for third-party readers [R1]. If Readium EPUB blocks a must-have, evaluate **Foliate-js in WebView** (used by Anx and Foliate-derived Readest; MIT, but unstable API) [A11][A12]. If PDFium fails on the real corpus, evaluate **PSPDFKit** via Readium's adapter (commercial), **Android PdfRenderer/Jetpack PDF** (API 35 features, PreV to API 30) behind a custom adapter, or a separate PDF screen [R8][P1]. Do not copy GPL/AGPL app code unless the license fits distribution [A7][A9].

### Unknowns to spike (in order)

1. **Per-page read tracking in reflowable EPUB.** Decide the unit (Readium positions vs app-created locator buckets vs rendered-page snapshots on a reference layout) and verify: jump to 90% leaves 0–89% unread; going back and re-reading does not double-count; font/screen-size changes do not corrupt read state; PDF pages track exactly by `page=N`. **Pass criterion:** automated tests over a 10-book EPUB corpus + 3 PDFs with jumps, TOC navigation, search jumps and layout changes.
2. **Highlight/annotation anchor durability.** Test selection, save, font/theme/size/orientation changes, process kill, export/re-import, repeated phrases, footnotes and multi-paragraph ranges; verify text-quote re-anchoring does not land on the wrong occurrence. If mis-anchoring is common, add an app-managed CFI/DOM-range anchor layer. **Pass:** 95%+ exact re-anchor on the corpus with zero silent wrong-occurrence highlights [target is our own, not a vendor benchmark].
3. **PDFium on a realistic corpus.** Test 20+ real PDFs (textbook, scanned, two-column, CJK/RTL, 100–300 MB, 500+ pages): open time, memory, page-turn latency, zoom/pan, links, rotation, cutouts and locator restore. Re-test the 3.4.0 page-number fix and migration. **Pass:** no OOM on the agreed maximum file size and page turns below an agreed budget on a low-end reference device.
4. **Accessibility and typography stress.** TalkBack traversal of EPUB and PDF canvases, system font scale 200%, display size large, OLED true black, brightness gesture, hardware page-turn keys, switch access. **Pass:** a documented TalkBack script for open → navigate → select → highlight → TOC → search. Note that Readium's own FXL workaround disables system text zoom [R27].
5. **Compose interop and lifecycle.** Configuration changes, process death/restore, edge-to-edge insets and cutouts (including the old 2.0.0-beta.1 PDF cutout caveat [R4]), nested scrolling in scroll mode, predictive back, multi-window. **Pass:** state survives rotation/process death and returns to the same locator.
6. **Sync semantics across devices.** Two devices with different font size and screen size; offline edits on both; conflict resolution; clock skew; repeated sync; server stores locator JSON losslessly. **Pass:** converge to the same reading location and preserve all annotations/read intervals, or surface an explicit conflict.
7. **Secondary features if in scope:** TTS in background (audio focus, media notification/MediaSession, missing voice data) [R10]; CBZ/ImageNavigator memory with 300-page archives; in-book search latency and paging on large books; dictionary/translation handoff via selection callback [R17].

## 6. Sources

### Readium Kotlin

- [R1] README / feature matrix — https://github.com/readium/kotlin-toolkit/blob/develop/README.md
- [R2] Release 3.4.0 — https://github.com/readium/kotlin-toolkit/releases/tag/3.4.0
- [R3] CHANGELOG — https://github.com/readium/kotlin-toolkit/blob/develop/CHANGELOG.md
- [R4] Migration guide — https://github.com/readium/kotlin-toolkit/blob/develop/docs/migration-guide.md
- [R5] Navigator guide — https://github.com/readium/kotlin-toolkit/blob/develop/docs/guides/navigator/navigator.md
- [R6] Preferences guide — https://github.com/readium/kotlin-toolkit/blob/develop/docs/guides/navigator/preferences.md
- [R7] Web (Compose) navigators guide — https://github.com/readium/kotlin-toolkit/blob/develop/docs/guides/navigator/web-navigators.md
- [R8] PDF guide — https://github.com/readium/kotlin-toolkit/blob/develop/docs/guides/pdf.md
- [R9] PDFium adapter README — https://github.com/readium/kotlin-toolkit/blob/develop/readium/adapters/pdfium/README.md
- [R10] TTS guide — https://github.com/readium/kotlin-toolkit/blob/develop/docs/guides/tts.md
- [R11] Content extraction guide — https://github.com/readium/kotlin-toolkit/blob/develop/docs/guides/content.md
- [R12] Accessibility guide — https://github.com/readium/kotlin-toolkit/blob/develop/docs/guides/accessibility.md
- [R13] Opening publications guide — https://github.com/readium/kotlin-toolkit/blob/develop/docs/guides/open-publication.md
- [R14] Locator.kt — https://github.com/readium/kotlin-toolkit/blob/develop/readium/shared/src/main/java/org/readium/r2/shared/publication/Locator.kt
- [R15] EpubPositionsService.kt — https://github.com/readium/kotlin-toolkit/blob/develop/readium/streamer/src/main/java/org/readium/r2/streamer/parser/epub/EpubPositionsService.kt
- [R16] PdfPositionsService.kt — https://github.com/readium/kotlin-toolkit/blob/develop/readium/streamer/src/main/java/org/readium/r2/streamer/parser/pdf/PdfPositionsService.kt
- [R17] EpubNavigatorFragment.kt — https://github.com/readium/kotlin-toolkit/blob/develop/readium/navigator/src/main/java/org/readium/r2/navigator/epub/EpubNavigatorFragment.kt
- [R18] EpubNavigatorViewModel.kt — https://github.com/readium/kotlin-toolkit/blob/develop/readium/navigator/src/main/java/org/readium/r2/navigator/epub/EpubNavigatorViewModel.kt
- [R19] EPUB JS utils (rangeFromLocator / TextQuoteAnchor) — https://github.com/readium/kotlin-toolkit/blob/develop/readium/navigator/src/main/assets/_scripts/src/utils.js
- [R20] DecorableNavigator.kt — https://github.com/readium/kotlin-toolkit/blob/develop/readium/navigator/src/main/java/org/readium/r2/navigator/DecorableNavigator.kt
- [R21] SearchService.kt — https://github.com/readium/kotlin-toolkit/blob/develop/readium/shared/src/main/java/org/readium/r2/shared/publication/services/search/SearchService.kt
- [R22] PdfiumPreferences.kt — https://github.com/readium/kotlin-toolkit/blob/develop/readium/adapters/pdfium/navigator/src/main/java/org/readium/adapter/pdfium/navigator/PdfiumPreferences.kt
- [R23] LICENSE (BSD-3-Clause) — https://github.com/readium/kotlin-toolkit/blob/develop/LICENSE
- [R27] R2FXLPageFragment.kt (forces textZoom=100) — https://github.com/readium/kotlin-toolkit/blob/develop/readium/navigator/src/main/java/org/readium/r2/navigator/pager/R2FXLPageFragment.kt
- [R25] Test App — https://github.com/readium/kotlin-toolkit/tree/develop/test-app
- [R26] Palace Project android-r2 (Readium 2 wrapper) — https://github.com/ThePalaceProject/android-r2

### Open-source readers

- [A1] Anx Reader README — https://github.com/Anxcye/anx-reader/blob/main/README.md
- [A2] Anx Reader local foliate-js URL + pubspec + vendored PDF.js — https://github.com/Anxcye/anx-reader/blob/main/lib/utils/webView/gererate_url.dart , https://github.com/Anxcye/anx-reader/blob/main/pubspec.yaml , https://github.com/Anxcye/anx-reader/tree/main/assets/foliate-js/src/vendor/pdfjs
- [A3] Book's Story README — https://github.com/Acclorite/book-story
- [A4] Book's Story on F-Droid — https://f-droid.org/en/packages/ua.acclorite.book_story/
- [A5] Book's Story Gradle dependencies — https://github.com/Acclorite/book-story/blob/master/app/build.gradle.kts
- [A6] LibreraReader README — https://github.com/foobnix/LibreraReader
- [A7] Librera on F-Droid — https://f-droid.org/en/packages/com.foobnix.pro.pdf.reader/
- [A8] Librera sync FAQ — https://librera.mobi/faq/setting-up-synchronization/
- [A9] KOReader README — https://github.com/koreader/koreader
- [A10] KOReader user guide — https://koreader.rocks/user_guide/
- [A11] foliate-js README — https://github.com/johnfactotum/foliate-js
- [A12] Readest README — https://github.com/readest/readest
- [A13] Book's Story PDF text extraction (PDFBox) — https://github.com/Acclorite/book-story/blob/master/app/src/main/java/ua/acclorite/book_story/data/parser/content/PdfContentParser.kt

### Commercial apps (vendor pages; claims not independently tested)

- [C1] Moon+ Reader — https://www.moondownload.com/
- [C2] Moon+ Reader FAQ — https://www.moondownload.com/faq.html
- [C3] ReadEra — https://readera.org/
- [C4] ReadEra Premium — https://readera.org/premium
- [C5] PocketBook Reader — https://pocketbook.ch/en-ch/app
- [C6] Kindle reading apps: accessible reading options — https://www.amazon.com/gp/help/customer/display.html?nodeId=TABlJ4ot69emTO8jJG
- [C7] Google Play Books: add bookmarks, notes & highlights (Android) — https://support.google.com/googleplay/answer/3165868?hl=en&co=GENIE.Platform%3DAndroid
- [C8] Google Play Books: save, export & download annotations (computer) — https://support.google.com/googleplay/answer/3165868?hl=en&co=GENIE.Platform%3DDesktop
- [C9] Google Play Books: upload PDF and EPUB files — https://support.google.com/googleplay/answer/11012086?hl=en&co=GENIE.Platform%3DAndroid
- [C10] Google Play Books: change font size, color & more — https://support.google.com/googleplay/answer/9755756?co=GENIE.Platform%3DAndroid&hl=en
- [C11] Google Play Books: buy & read ebooks (viewing options) — https://support.google.com/googleplay/answer/185545?co=GENIE.Platform%3DAndroid&hl=en

### Android platform

- [P1] Android 15 features: PDF improvements — https://developer.android.com/about/versions/15/features
- [P2] PdfRenderer API reference — https://developer.android.com/reference/android/graphics/pdf/PdfRenderer
- [P3] Access documents from shared storage (Storage Access Framework) — https://developer.android.com/training/data-storage/shared/documents-files
