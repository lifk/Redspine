# S1 + S2 spike results — Blood-native EPUB reader and selection/highlights

Package: `spike_reader` (Blood v0.0.19, Linux x86-64, headless). Directory:
`/home/luis/Projects/sanguine/spikes/s1-s2-reader/`.

## Deliverables

| Path | Purpose |
|---|---|
| `package.blood`, `package.lock` | self-contained package; pinned Blood `xml` and `zip` dependencies only |
| `fixtures/mini.epub` | real tiny EPUB 3 fixture (3,076 bytes): `mimetype`, `META-INF/container.xml`, `OEBPS/content.opf`, 3 text chapters (`ch1.xhtml`, `ch2.xhtml`, `ch3.xhtml`), image-only spine item (`plate.xhtml`), CSS file, 1×1 PNG; headings, paragraphs, `em`/`strong`, links/footnote, image, UTF-8/CJK/emoji/combining marks, repeated phrase, `display:none` text |
| `tools/gen_fixture.py` | reproducible fixture generator |
| `src/text.blood` | `epub_text_v1` normalization, Unicode code-point counts/slicing, manifest + SHA-256 |
| `src/ranges.blood` | canonical half-open range normalize/union/subtract/frontier algebra |
| `src/dom.blood` | tolerant-enough XHTML/XML arena tree builder on `pkg/xml` tokens, entity decoding |
| `src/flow.blood` | XHTML → styled block/inline flow tree with exact local canonical ranges |
| `src/epub.blood` | `pkg/zip` container → OPF → spine → XHTML → text model + flows; manifest verification; fixed-layout rejection |
| `src/layout.blood` | pure-Blood greedy grapheme layout + pagination, line/glyph geometry, page canonical ranges, headless dumps |
| `src/tracking.blood` | tracking controller per doc 04: per-device positions, dwell/exposure, evidence, masks, derived coverage/frontier/furthest/suggested_finish, explicit finished |
| `src/selection.blood` | hit testing, selection between points, word ranges, highlight run splitting, highlight rects |
| `src/main.blood` | headless CLI printing manifest + page-text dumps under 3 layouts |
| `src/*_tests.blood` | 31 tests (text 5, EPUB 7, layout 4, tracking 9, selection 6) |

No extra local helper packages were needed. No `pkg/ui` code was used.

## Exact commands and outputs

```sh
export PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH
cd /home/luis/Projects/sanguine/spikes/s1-s2-reader

blood check
# ok: check

blood test --release
# ok listed=0 picked=31 executed=31 passed=31 failed=0 skipped=0 refused=0
# real 0m1.106s, user 0m9.020s, sys 0m2.219s (fresh release build of all tests)

blood test
# ok listed=0 picked=31 executed=22 passed=31 failed=0 skipped=0 refused=0 cached=9
# real 0m0.232s

blood build spike_reader.main -o /tmp/opencode/spike_reader
# ok: built spike_reader.main -> /tmp/opencode/spike_reader (488,968 bytes)

/tmp/opencode/spike_reader fixtures/mini.epub
# real 0m0.001s; 74 lines output
```

Exact CLI head:

```text
title: The Quiet River
manifest: {"version":"epub_text_v1","spine":[{"index":0,"href":"ch1.xhtml","weight":302,"cumulative":0},{"index":1,"href":"ch2.xhtml","weight":235,"cumulative":302},{"index":2,"href":"plate.xhtml","weight":1,"cumulative":537},{"index":3,"href":"ch3.xhtml","weight":166,"cumulative":538}],"total":704,"text_model_hash":"sha256:3fc23fae6ca794eb415834862c402ebab12c84b1dabbb6b72f366518c087b859"}

===== layout small-16px-360x520 : pages=1 glyphs=301 =====
passage [100,140) text=[emembers the water. It was a bright cold] laid_out_equal=true
===== layout large-24px-260x230 : pages=5 glyphs=301 =====
passage [100,140) text=[emembers the water. It was a bright cold] laid_out_equal=true
===== layout dense-13px-430x300 : pages=2 glyphs=301 =====
passage [100,140) text=[emembers the water. It was a bright cold] laid_out_equal=true
```

`laid_out_equal=true` is computed from the laid-out glyphs of each page partition and compared
with the canonical slice; page dumps are printed in full by the CLI.

## What passed (by requirement)

### 1. `epub_text_v1` text model

- `pkg/zip` reads the real fixture; `pkg/xml` scanner drives the tolerant arena DOM; OPF spine order
  and manifest href resolution (`..`, `.`, leading `/`) are tested.
- Normalization is applied per text node: runs of ASCII whitespace (space, tab, CR, LF, FF, VT)
  collapse to one U+0020; no trimming inside a node and no separator insertion between nodes
  (visible in ch3: `First item` + `Second item` become `First itemSecond item`).
- Weights are `max(1, code-point count)`; counts are Unicode scalar values, proven for ASCII, CJK
  (`山海经`), emoji (`😀` = 1), ZWJ emoji (`👩‍💻` = 3 scalars) and combining marks
  (`cafe\u{0301}` = 5 scalars vs composed `café` = 4).
- Golden fixture numbers: weights `302, 235, 1, 166` (sum `704`); cumulative `0, 302, 537, 538`;
  image-only `plate.xhtml` has weight `1` and empty canonical text; hash
  `sha256:3fc23fae6ca794eb415834862c402ebab12c84b1dabbb6b72f366518c087b859`
  hardcoded in the test; exact manifest JSON compared.
- Hash input definition (documented in `text.blood`): `epub_text_v1\n` then one line per spine item:
  `spine\t<index>\t<href>\t<weight>\t<sha256(normalized_text)>\n`; SHA-256 of that string, prefixed
  `sha256:`. SHA-256 verified against FIPS `abc` and empty vectors.
- `verify_manifest` detects wrong total, weight+href, and per-spine text hash with diagnostics.
- A script/style/noscript/template test proves those subtrees are skipped even inside body, while
  `display:none` text stays in the canonical model and is excluded from flow runs/layout.
- Malformed ZIP is rejected (`BadZip`); an in-memory fixed-layout EPUB
  (`rendition:layout = pre-paginated`) is rejected (`FixedLayout`).

### 2. Pure-Blood flow layout / pagination

- Flow tree carries blocks (`Paragraph`, `Heading1..3`, `ListItem`, `Blockquote`, `Pre`,
  `Figure`, `Rule`, `TableCell`, `Generic`), inline styles (bold/italic/underline/code/sup/sub/
  link/hidden), links (`href`), image refs; every text run has exact `[start,end)`.
- Layout uses `std.text` extended grapheme clusters (UAX #29, Unicode 18.0.0 tables) and terminal
  cell widths; glyph advance is a deterministic half-em per cell (`font_size * cells / 2`).
  Geometry is in abstract pixel-like units; no fonts/GUI/shaping are required.
- Six layouts tested (font sizes 13/16/18/24/28, six viewport sizes including portrait/landscape,
  different margins/line heights): ch1 (`301` glyphs, `302` code points) and ch2 (`235` glyphs) are
  covered exactly once; ch3 (`155` glyphs) covers `157` visible code points, leaving the 9-code-point
  hidden phrase out; plate yields one page with range `[0,1)` and an image placeholder.
- Every page range is the normalized union of its glyph ranges; line glyph ranges partition the
  glyph vector contiguously; geometry assertions check margins, wrapping edges and page bounds.
- Headless reflow proof: passage `[100,140)` has the same 40-code-point slice under all 6 layouts
  (`laid_out_text_in_range == cp_slice`), page sets differ, dumps differ, and at least 3 distinct
  page counts occur. 3 layouts in CLI give `1`, `5`, and `2` pages.

### 3. Tracking controller

- Controller state: per-device emitted positions (keys/HLC-like logical monotonic keys), visibility
  `active` flag, dwell accumulation, pending qualified ranges, append-only evidence, masks,
  `finished`/`finished_at_ms`; derived read ranges, covered units, coverage permille, contiguous
  frontier, furthest read end, max visited end, suggested finish.
- Golden tests (all pass):
  - **Jump to end invariant**: open at page 0 for 50 ms, jump to end → 2 positions (`Open`, `Jump`),
    0 evidence, coverage 0, frontier 0, furthest 0, suggested false, finished false, max visited
    302; flushing at 50 ms and at 50+999 ms still 0 evidence; at 50+1000 ms evidence is exactly the
    destination page, skipped middle absent, frontier remains 0. Fresh open at the end is equivalent.
  - **Skip by entry point**: `Jump`, `Toc`, `Search`, `Link`, `Footnote`, `Bookmark`, `Restore`,
    `Reflow` each add a position; cycling viewports for 100 ms each yields 0 evidence and unchanged
    coverage; only the final viewport after a full 1000 ms dwell emits evidence.
  - **Sequential reading**: 3 pages, 1000 ms dwell each → 3 evidence ops, read set exactly
    `[0,302)`, covered 302, 1000‰, frontier 302, furthest 302, suggested finish true, finished
    false; `mark_finished` sets finished and clears suggestion; explicit finish at 0% is allowed;
    95% rule test: 96% without final unit → no suggestion; 99% without final unit → no suggestion;
    100% with final unit → suggestion.
  - **Mask + reread**: whole reset hides all older evidence (coverage 0, frontier 0, evidence still
    append-only 2 entries, positions unchanged); re-reading page 1 emits a newer key and restores
    only page 1; re-reading page 0 restores both; range mask hides page 0 while leaving page 1;
    subsequent explicit manual/import mark-read is visible after a mask.
  - **Reflow equivalence**: six layouts sequentially read → identical read set `[0,302)`, covered
    302, 1000‰, frontier/furthest 302, suggested finish true; at least 3 distinct page counts.
  - **Reflow adds zero evidence**: 400 ms exposure then reflow → 0 evidence, `Reflow` position
    recorded, flush adds 0; new layout needs full 1000 ms before its page emits; previously flushed
    page survives reflow, new layout adds only after its own dwell.
  - **Dwell/visibility**: thresholds 500/1000/2000 ms tested at `dwell-1` (no) and `dwell` (yes);
    backgrounding at 600 ms discards unqualified exposure, re-show at 700 ms requires 1000 ms of
    active time (no at 1200, yes at 1700); qualified pending evidence flushes on hide.
  - **Mismatch**: `disable_evidence("text_model_mismatch ...")` → 0 evidence despite 10 s exposure,
    positions still recorded, `max_visited_end > 0`.
  - **Per-device positions/resume**: three updates across two devices preserve both devices'
    latest positions and pick the greatest key for resume; evidence comes only from the final
    visible viewport.

### 4. S2 selection / highlight geometry

- **Hit testing**: every one of the 301 ch1 glyphs was tested at its left and right edge on its
  page; all mapped to exact `cp_start`/`cp_end` (602 boundary checks), plus half-glyph tests; an
  image-only page returns `.None`.
- **Selection**: hit points across wrapped lines, heading/paragraph boundaries and pages return the
  exact ordered canonical range; reversed drag returns the same range; full cross-page selection
  (page 0 → page 2) returns `(0,302)` and the full quote.
- **Unicode**: ASCII word `Nothing`; CJK each scalar (`山`, `海`) and a 2-scalar CJK selection;
  `😀` selects as 1 code point; composed `café` 4 code points; decomposed `cafe\u{0301}` 5 code
  points with the combining mark staying with `e` as one layout cluster (cannot hit-split it);
  ZWJ emoji `👩‍💻` selects as one 3-code-point grapheme cluster.
- **Styled run splitting**: highlighting inside italic `Nothing` through bold `every stone` splits
  runs into pieces that partition all text, preserve order/text/style/`run_index`, highlighted
  pieces partition `[hs,he)` exactly, and include both italic and bold highlighted pieces; zero-
  length highlight leaves runs intact.
- **Repeated phrase**: `the quiet river` occurs twice in ch2 at distinct canonical offsets; highlight
  rects and highlighted text for each range stay within its own occurrence and never touch the
  other; splitting uses range position, not quote lookup.
- **Cross-layout / cross-page**: highlight from `The quiet river runs` through
  `remembers the water.` gives the same quote, exact partition of `[hs,he)` by line rects, exact
  selection range and identical highlighted text under all 6 layouts; rect pages match
  `pages_for_range`; multi-page rects observed (small layout spans 3 pages); at least 3 distinct
  page placements.

## Limitations and gaps (honest)

- **NFC**: Blood v0.0.19 `std` has no Unicode normalization tables. This implementation performs
  UTF-8-valid whitespace collapse only; NFC is **not** applied. The fixture deliberately keeps
  `cafe\u{0301}` (5 code points) distinct from `café` (4 code points). Before v1 parity with the
  server, port/implement NFC composition (and canonical ordering) or add shared normalization to
  Blood std; the manifest version/hash will change if NFC is added.
- **CSS subset**: external stylesheets (the fixture's `style.css`) are ignored. Only tag semantics
  plus inline `style="display:none"`, `font-weight:bold/700`, `font-style:italic`,
  `text-decoration:underline`, and `class="hidden"` are recognized. No cascade/selectors, colours,
  backgrounds, margins/padding/indent controls, borders, `page-break-*`, generated content, ruby
  beyond flattening, floats/flex/grid, or remote fonts. Tables are flattened to cell blocks; lists
  have indent but no bullets; `pre` canonical whitespace is collapsed like all text.
- **Layout engine**: no `pkg/ui` text shaping, font files, bidi/RTL reordering, justification,
  hyphenation, real image decoding or GPU rendering. Advances are half-em terminal-cell
  approximations; wrapping is greedy per grapheme cluster (can leave a space at a line start).
  Page ranges are recomputed by scanning glyphs; no LRU/page cache or off-thread layout. No
  Android/device performance numbers; 60 fps drag, ≤300 ms first page and ≤16 ms page turn targets
  remain unmeasured. The only timings here are a 1 ms CLI run, 1.106 s fresh release test run and a
  488 KB test binary on this machine.
- **Parsing gaps**: XHTML parsing relies on the strict incremental `pkg/xml` scanner; it is
  tolerant of mismatched end tags but not of general malformed HTML5 (unclosed void tags, stray
  `<`, raw `&`), so malformed XHTML fails rather than recovering. Only a small named-entity subset
  is added beyond XML's five entities. `pkg/xml` errors are collapsed to `InvalidXhtml`/`BadOpf`.
  OPF support is minimal: no NCX/nav TOC extraction, authors/series metadata, cover parsing, DRM
  detection, `linear="no"` filtering, or remote-resource policy; `BadZip` is detected, other zip
  errors map to `MissingEntry`.
- **Text model verification**: `verify_manifest` is implemented and tested at the package level;
  the controller has a tested `disable_evidence` path, but opening a mismatched EPUB does not yet
  automatically wire manifest failure into the controller in this spike.
- **Tracking model**: keys are a simple monotonic integer clock, not a full HLC with wall-clock
  drift/tie-breaks/devices. State lives in memory (`Vec`), with no bsqlite outbox, crash recovery,
  snapshots, or compaction. Dwell is accumulated for the whole current viewport rather than per
  code point; scroll-mode periodic sampling is not implemented (paginated mode is the reference).
  There is no session/active-time recording, partial-page visibility percentage, or distinct
  `manual`/`import` position handling. `reflow` records a position with reason `Reflow` (doc 04
  lists `page_turn`/`jump`/etc.; the app should map it as needed). `max_visited_end` is max reported
  `global_offset`, not the end of the visible page.
- **Selection/highlights**: selection endpoints align to grapheme clusters, so an arbitrary
  code-point offset inside a combining sequence or ZWJ emoji is not selectable/highlightable.
  Word segmentation is a small locale-independent heuristic (ASCII/Latin alphanumerics, one
  cluster per CJK/emoji/punctuation); no dictionary/CJK word segmentation, sentence selection,
  RTL/bidi, or vertical text. Highlight rects are one bounding box per line; styled pieces split
  only text runs, not images. There is no selection handle/gesture UI, clipboard, annotation
  storage, LWW/conflict copies, notes, or export — only S2 geometry/range proof.
- **Corpus size**: one 3 KB fixture with 4 spine items and 704 canonical code points; tests use 31
  cases and 6 layouts, not the 10-book corpus or 50+ EPUB parity corpus in doc 04 §9. No fuzzing
  campaign has been run beyond deterministic range/Unicode cases.