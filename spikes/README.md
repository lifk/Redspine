# Spikes

M1 feasibility spikes for the Blood-first Redspine design. Each directory is an independent Blood package (or a small set of packages) with its own `RESULTS.md` recording commands, evidence, numbers and gaps.

| Spike | Directory | Question |
|---|---|---|
| S1 + S2 | `s1-s2-reader/` | Can Blood parse/lay out EPUB, map canonical ranges, track truthful reading, and support exact selection/highlights? |
| S3 | `s3-pdf/` | How do we rasterize PDF pages (PDFium FFI vs platform bridge), and what does Blood `pkg/pdf` give us? |
| S4 | `s4-android/` | Can Blood `pkg/ui` + `ui.android` + the C23 NDK host produce and run an Android app, and what platform bridges are needed? |
| S5 | `s5-web/` | Can Blood `pkg/ui` web host run the admin UI in a browser (or does the Blood server-HTML fallback win)? |
| D1 | `d1-store/` | Does bsqlite/sql.sqlite handle Redspine's schema, FTS5, WAL, migrations, backup and D1 performance? |
| N1 | `n1-http/` | Can `pkg/http` + Blood auth (cookie/CSRF, Argon2) run Redspine's API slice behind a reverse proxy? |
| A1 | `a1-acquire/` | Can the Blood IRC/DCC helper logic pass a mock-server suite with safe extraction/policy? |
| S6 | `s6-sync/` | Do the sync ops/snapshot/compaction/log-epoch rules converge under randomized multi-device schedules? |
| P1 | `p1-psychoscript/` | Can embedded PsychoScript v0.22 + a custom Redspine `ps.Host.fetch` bridge run a Hitomi-like Range/binary/SHA-256/image script on Blood 0.0.28? |

The compiler is Blood v0.0.19 at `<blood-bin>/blood` (add its directory to `PATH`). Reference source and docs: `<tmp>/blood-src` (start with `skills/blood/SKILL.md` and `docs/guide/`). Fetched packages are pinned by `package.lock`; do not edit `.blood/` caches.
