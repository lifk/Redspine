# Blood agent reference

Last updated: **2026-12-25** (daily Blood ecosystem check).  
Source of truth: official [`anomalyco/blood`](https://github.com/anomalyco/blood) docs and skill, checked against Redspine's [`.blood-version`](../../.blood-version).

## Current state

- Redspine pins **Blood 0.0.21** in `.blood-version`.
- Latest Blood release: **v0.0.22** (2026-12-24T05:33Z). Upgrade is available; see [research 09](../../research/09-blood-ecosystem-2026-12-24.md) for release notes/breaking changes.
- Official `blood` skill installed globally at `~/.config/opencode/skills/blood/`; refreshed on 2026-12-25 from upstream `dev` (v0.0.22 snapshot plus post-release doc fixes). Read `SKILL.md` + `references/{language,errors,traps}.md` when working on `.blood` code.

## Actionable guidance changed since the v0.0.22 release tag

From upstream `dev` docs/skill commits (all after v0.0.22; verify against the pinned toolchain before using features that may be dev-only):

- **Closures / function pointers** ([language.md](https://github.com/anomalyco/blood/blob/dev/skills/blood/references/language.md), [traps.md](https://github.com/anomalyco/blood/blob/dev/skills/blood/references/traps.md), PRs #5016/#5221):
  - Pass a capturing closure straight to a call.
  - Only a function/closure with **no captures, `needs` or `fails`** can be stored or returned, declared as `fn(T) -> R` (for example `let f: fn(u64) -> u64 = { x => x + 1 }`). Call a stored field with `let run = job.run; run(2)`.
  - A parameter written `T -> R` can only be called or forwarded, not stored; to store/return it declare `fn(T) -> R`.
  - A closure literal cannot name a failure set (types can forward `fails E`).
- **`dyn` trait objects do not exist yet** (commit `95eaaad3`, #4447): `dyn Shape -> R` parses tighter than `->` but fails `unsupported_type`. Use an `enum`, generics `<T: Trait>`, or `service` + `layer`.
- **`is` or-pattern bindings** (commit `c0c8a4ca`, #653): `if k is .A(v) | .B(v) { v } else { ... }` is accepted when every alternative binds the same names.
- **UTF-8 slicing trap `utf8_boundary`** (commit `9cc1cf27`, #4323): `s[a..b]` traps if it splits a UTF-8 scalar; use `.chars()` or `.is_char_boundary(i)`.
- **JSON field attr `@std.Json(omit_empty)`** documented in `blood guide std` (commit `5fcd40fb`, #4471).
- **Stdio/collection docs refreshed** (skill `SKILL.md` dev): CLI example uses `std.sys.Stdio.read_all_bytes(std.u64.MAX)?.to_str()?`; `Vec.filled<T>(len, value)` is listed; `Stdio.read_in/write_out` show `fails { std.sys.IoError }`.
- **Style/naming docs merged** (commit `361b31c3`, #4765): upstream `docs/blood-style.md` + `docs/lexicon.md` became `docs/style.md` (and `docs/invariants.md`); skill now points there. The legacy skill scripts are being replaced by `blood-dev` (`check-examples`, `gen-errors`, `gen-std-sig`; commit `52199a04`).
- **JSON diagnostics / workspace-store refusal shapes** (commit `93309578`, #4630; traps.md): `no_project`, `no_store`, `cache_inside_checkout`, `invalid_slot`, `invalid_lock_name`, `unusable_cache`, `cache_io`; `blood --json check/load/build/lint` emits compact sorted `diagnostics: Vec<str>`. `blood --json build` without `ENTRY` reads the nearest `package.blood`.
- **Guide corrections** (commits `eb583f8f`/#1073, `38fea82e`/#4324, `97c691a8`/#3533, `8878acf5`/#4402): `provide { std.sys.Host }` charges capabilities lazily per stateless member demanded; when values are freed and where tasks work clarified; test attributes/sanitizer/dyn guidance added; rewrite verb, `Http.App` adapter, Windows install and SQLite sharing docs updated.

## How to use this

1. Load the `blood` skill before editing `.blood` files; its `SKILL.md` remains the primary quick reference.
2. For exact signatures run `blood guide <topic>` / `blood map --sig` with the pinned toolchain; do not rely on dev-only guide changes until Redspine upgrades.
3. Re-check this note on each upgrade; the daily Blood ecosystem check updates it when upstream skill/docs change.
