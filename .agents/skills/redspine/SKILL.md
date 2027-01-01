---
name: redspine
description: Work on Redspine — Blood server, shared Web/Android client, Web wasm host, Android reader, source plugins, verification commands and repository conventions. Use when a task touches Redspine files, its manga/light-novel source engine, CBZ reader, or needs the project's check/test/build workflow.
---

# Redspine workflow

This repository is **Redspine** (the folder name may say `sanguine`; that is legacy).

## Read first (single sources of truth)

1. `AGENTS.md` — current state, build/verify commands, working rules and the anti-drift rules.
2. `docs/agents/codebase-map.md` — package/module map, common-changes cookbook, invariants and traps.
3. `docs/agents/blood-reference.md` — pinned Blood toolchain (`.blood-version`/`workspace.blood`), language notes and upgrade history.
4. Load the global `blood` skill before editing any `.blood` file; `.blood-version` and the compiler are authoritative.
5. `DESIGN.md` — Obsidian & Crimson design system (read before any UI change).
6. Source-plugin work: `.agents/skills/port-source-plugin/SKILL.md`.

Do not copy volatile state (test counts, file inventories, Blood release status, plugin lists) into skills or historical design docs; read the docs above and check `git log --oneline -15` / `git status --short` first (other sessions may work in parallel).

## Verify (run what the task touches)

Canonical commands live in `AGENTS.md` §Build and verify. Typical loop:

- docs, migrations, env vars, toolchain pin or artifacts changed: `python3 scripts/check_agent_docs.py`
- workspace compile: `$HOME/.blood/bin/blood check`
- fast gate (static checks + all Blood unit tests + Android core): `bash scripts/verify-m2.sh --fast`
- client model: `$HOME/.blood/bin/blood test packages/client/src/model_tests.blood packages/client/src/model_jobs_tests.blood --engine native`
- server: `$HOME/.blood/bin/blood test packages/server`
- Android core: `BLOOD_BIN=$HOME/.blood/bin/blood bash packages/android/run-tests.sh`
- full offline gate: `REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 bash scripts/verify-m2.sh` (auto-detects the Android SDK)

Tracked generated artifacts must be rebuilt in the same commit as their sources (`packages/web/web/surface.wasm` after client/web UI changes; `packages/android/artifacts/redspine-android-debug.apk` after Android runtime changes); `scripts/check_agent_docs.py` enforces freshness.

## Public repository rule

This repository is public: never put the user's username, personal domains, local `/home/...` paths, private-library import details or screenshots of a real library into README, docs, scripts or evidence. Use demo fixtures.
