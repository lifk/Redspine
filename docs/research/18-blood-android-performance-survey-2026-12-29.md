# Blood Android performance ecosystem survey (2026-12-29)

Survey of Blood-language Android projects, apps, libraries and frameworks, done for the reader smoothness/prefetch work (M46). We searched GitHub topics/language, the awesome-blood lists, blood.tools/blood.so project directories, and cloned ~85 candidate repositories shallowly under `/tmp/opencode/blood-android-survey` (read-only vs Redspine). GitHub's `language:Blood` filter is unreliable (Blood is not recognised by linguist), so searches also covered `topic:blood-lang`, `ui.android`, `blood android`, `blood-lang` and awesome-list links.

**Bottom line:** the ecosystem is young. Only a handful of projects contain substantial custom native Android code; most mobile apps are thin apps over a vendored `pkg/ui/android` host, wrappers over Expo/React Native/native Android Views, or Android shells around a small Blood core. Real-device performance evidence exists in a few (Hyvel, bjpdict, Bloodstremio/bloodbeat, just-manga, Blood2D/b2d).

## Official runtime and libraries

- **anomalyco/blood** — reference `pkg/ui/android`: Vulkan 1.1 native host, `AChoreographer` single-outstanding-frame pacing, input queue, 16 MiB/1024-slot image store, glyph/text atlases with partial uploads, Fenwick `VList` virtualization, memo/Rev/Stamp and paint-only scroll residual. `BloodView` Java host adds ADPF/frame-timeline hints, adaptive refresh rate, and an OverScroller-style spline fling with `VelocityTracker`.
- **verification against our pin:** our `packages/android/host/pkg/ui/android` already matches v0.0.26 (latest `dev` only adds field-offset hooks and image-ID count changes, no Android perf fix to backport). Official examples/benchmarks: `settings_profile.blood`, `smoke.blood`, `motion_lab*.blood`, `bench/ui/` (zero-alloc warm frames, memos, virtual-list workload).
- **vinny/blood-android-fs** — SAF/OpenDocumentTree, fd/pread C11/JNI library (reusable for local manga folders).
- **AkashPriyadarshii/blood-jni-android**, **godynheil/blood-android-lib**, **meek72911/blood-android-kit**, **herefishyfish/nativescript-android-blood** — JNI/AAR scaffolds, generated bindings, host forks. Useful for bridge/build conventions (16 KiB ELF/APK alignment, trap checks, local frames).
- **jesseakc/blood-android**, **patelakash007/Blood-Termux** — Termux/Bionic toolchain docs and prebuilt compiler, not apps.

## Native UI stacks / frameworks

- **notes-supply/hyvel** — 50k+ LOC Android keyboard, best custom architecture reference. Retained `RenderNode` layers, direct `ByteBuffer` display lists, whole-pixel translations, tiny redraw trigger, historical touch samples fed to Blood, heavy work as off-thread orders, `--alloc`/frame-script tests, strict AGENTS rules ("a finger never waits for another process", draw only for state changes).
- **jersco/vein** — cross-platform Blood engine plus OpenGL ES/Vulkan Android painter; shader generation from one source, GPU driver trust list with crash-note fallback to GLES, renderer/painter seam testable headlessly; "draw never runs just to animate"; lazy lists; `AndroidBitmap_lockPixels` direct texture uploads; 16 MiB in-flight download semaphore; newest-request replacement.
- **alarivan/bloodstremio / bloodbeat** — custom GLES3 Android host, scene protocol with 180 ms animations run in C at vsync, RGB565/RGBA8 textures, partial text-atlas uploads, LRU texture pool, on-screen-first prefetch, decoded-pixel disk cache, bounded retries/backoff, 30 fps cap paths.
- **samar-58/venule**, **erkamyaman/blood-native**, **tuancookiez-hub/bone-native** (+ **ruiribeiro04/sinewkit**), **atresnjo/vein**, **sapatevaibhav/blood2D**, **bjarneo/b2d**, **Charled1/marrow**, **ebac-online/ebachat-blood** — alternative hosts/frameworks. Recurring practices: coalesced touch/input per frame, Choreographer only while animating, fixed texture pools, batch-breaking only on clip/shader/blend, glyph atlases, preallocated buffers, bounded read-ahead/image caches, Android native Views or software hosts for text/IME, careful JNI/local-frame/trap discipline.

## Apps built on the official host (or close forks)

- **vinny/bloodread** — closest manga/CBZ/EPUB/PDF reader domain analogue. Uses SAF, in-memory CBZ index, BitmapFactory bounds sampling, PdfRenderer. Main lessons are **anti-patterns to avoid**: hand-rolled C UI, one page slot overwritten synchronously on the event thread, full-page JNI byte[] copies + scaled bitmap copy, no prefetch/fling/cache.
- **holopengin/bjpdict** — OCR dictionary with production JNI/threading discipline: single-thread executors, latest-only OCR queue, `postEvent` back to UI, versioned asset extraction, two-call reply protocol, trap checks every JNI call, image slot reuse/release.
- **alarivan/bloodstremio**, **aRczi137/omnidash**, **azain47/blood-launcher**, **hyperpuncher/transfuse**, **mattstyles333/omarchy-remote**, **janWICKEDpro/ssh-vault**, **suphero/TooD**, **diachkow/chill**, **harryawk/blood-pulse**, **nfsprogramming/Water-Tracker-BLOOD**, **tedin7/ottagono**, **tedin7/chiaro** — launcher/streaming/tools/updaters; patterns: generation-cancelled async icon/app streaming, fixed 64-slot texture pools, non-blocking HTTP state machines, 4-thread executors, pure-Blood SVG icons, atomic .part writes, memory-pressure trimming.
- **Majkey25/...**, **QuillDev/Nanime**, **QuillDev/nako-launcher**, **Voltati/bloodlet**, **caionunespn/bloodify**, **rubro**, **DE5DES/just-seen**, **Dukko/bleedr** etc. — Blood Native or custom native-view apps; list virtualization, fixed heights, no per-row blur/gradient, prefetch windows around scroll, `maintainVisibleContentPosition` workarounds for Android flings.

## Closest manga/image-reader pipelines

- **DE5DES/just-manga** — Kotlin/Android engine with Blood Native UI. Bounds decode → power-of-two `inSampleSize` → max dimension 4096; `RGB_565` where acceptable or `ImageDecoder` `ALLOCATOR_SOFTWARE`; target decode ~1.4–1.6× screen dimensions; 3-thread decode pool; in-flight dedupe; LRU 48–192 MB; prefetch offsets `[+1,+2,-1,+3,+4]`; cancel/prefetch on page select and chapter switch; RecyclerView cache size 6.
- **alarivan/bloodstremio** images: 3 worker threads, queue cleared on new list, on-screen images first then off-screen, LRU 96 slots, RGB565 decoded-pixel disk cache with LRU trim, direct bitmap-lock upload.
- **Dead-simple pitfalls observed:** `Future.cancel(false)` cannot stop a running native decode; cache keys without target size return wrong resolution after zoom/density change; synchronous cache-hit callbacks run on UI; full-resolution prefetch blows memory; 16 MiB official image store fits only a few 1080×2400 RGBA pages.

## Applied to Redspine (M46)

Adopted immediately from the survey and Mihon/AndroidX reference behavior:
- native OverScroller spline fling matching Mihon/AOSP (including min/max fling velocity);
- historical touch samples for velocity (Hyvel/official host practice);
- priority-ranked image queue with out-of-window abort and current-page-first download, now prefetching 8 ahead / 4 behind with a matching 13-page render band;
- direct `ui.WindowHost` external uploads/clears instead of per-image `Window.adopt`/`detach`;
- paint-only `.Paint` frame scheduling for image-only texture updates (no full rebuild);
- 1536 px reader page decode cap so 25 retained slots fit inside the 160 MiB host image budget;
- reader draw no longer clones the full model per page; per-scroll key allocation removed; touch scroll bypasses triple hover routing and unrelated action polling.

Larger follow-ups worth considering (not needed for this pass): move the reader page band to `VList`/Paint-only `shift_list` within overscan; memoize static chrome via `View.memo`/`ui.Rev`; evaluate fixed image-memory budgets/LRU for >25-page retention and optional lower-memory RGB565 paths; add instrumented frame-time traces or `--alloc` budgets to reader scroll tests.
