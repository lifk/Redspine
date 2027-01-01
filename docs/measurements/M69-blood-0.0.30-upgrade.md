# M69 — Blood v0.0.30 upgrade

**Date:** 2027-01-01  
**Compiler:** Blood v0.0.30 (`blood 0.0.30 (#b47e811c, store vintage #0a10e4f8)`)  
**Scope:** Apply the v0.0.30 point release on top of the pinned v0.0.29 toolchain before the next simplification/performance pass.

## 1. Release and upgrade path

- **v0.0.30** was published 2027-01-01T02:42:17Z at tag commit `c28f09053cb2fdabfd3bd6ee6aa8222ad3614309` (14 commits after v0.0.29; `api-diff`: **0 removed / 0 changed / 0 added**).
- Installed the toolchain with `blood update` (verified `blood 0.0.30 (#b47e811c, store vintage #0a10e4f8)`), refreshed `package.lock` for all 25 Blood packages to `c28f09053cb2`, bumped `.blood-version`/`workspace.blood` to `0.0.30`, and ran `blood rewrite --to 0.0.30 --from 0.0.29 --apply` (no source rules/migration needed).
- Release-focused fixes relevant to Redspine: ownership now rejects rebinding a lent local while an inline slot borrow is live and rejects storing/returning a `view buf<T>` formed from a lent local (`view_escapes`); baked-const layout consistency, `pkg/tar`/`pkg/walk`/`pkg/grpc`/`pkg/grammar` fixes; `OLDEST_CHECKOUT_PIN` raised to 0.0.30. Non-Windows AArch64 now requires Clang 18+ (local Android NDK build remains fine).
- No Redspine source changes were required for the compiler upgrade itself: `blood check --all-errors` passed cleanly.

## 2. Artifacts and docs

- Rebuilt `packages/web/web/surface.wasm` and the signed Android APK with the 0.0.30 toolchain (APK **0.2.226**, SHA-256 `79eabcffe2a17dfe0fd226e08bf6b1c18db3f344760470d5f755f2525d166416`).
- Updated pin docs and scripts: `AGENTS.md`, `docs/DEVELOPMENT.md`, `docs/agents/blood-reference.md`, `docs/agents/codebase-map.md`, living design docs, `THIRD_PARTY_NOTICES.md`, `scripts/verify-m2.sh`, `scripts/make-release.sh`.
- Same pass adopted first-party simplification/performance improvements tracked in [M70](M70-first-party-html-cache.md) and the ecosystem review in [research 29](../research/29-blood-0.0.30-opportunities-2027-01-01.md).

## 3. Verification

- `blood check --all-errors` OK; `blood lint --format=compact` exit 0.
- Server **95/95**, client model/jobs **173/173**, sync-store **15/15**, egress/egress_tls **9/9**, metadata **8/8**, Android core **57/57**, EPUB property tests **2/2**.
- Full offline + Android gate: `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` **PASS=26 FAIL=0** in 99 s (live contract 78, sync 86, ingest 120, acquire 33, TLS 21, backup 33, Calibre 3, Web real smoke OK, Android APK build OK, agent docs OK).
