# 20 — PsychoScript v0.22 fit for Redspine source plugins

**Date:** 2026-12-30  
**Scope:** evaluate latest `anomalyco/psychoscript` as an embedded JS plugin runtime (specifically for Hitomi-like sources) against Redspine's pinned Blood 0.0.28.  
**Tags:** `[V]` re-run/checked locally, `[C]` upstream claim not re-run, `[I]` recommendation.

## Bottom line

- **Fit is now good.** The old `docs/research/05-blood-readiness.md` picture (Blood 0.0.18, private `pkg/regex`, no binary HTTP) is stale. Modern PsychoScript (v0.22.0) is a pure-Blood ECMAScript VM with a capability-free core, built-in binary `fetch` / typed-array / crypto digest support, host-callback transport, limits, snapshots, and MIT license.
- **Blood 0.0.28 compatibility is a one-line patch** in `psychoscript/host/src/host.blood`: map new `std.sys.IoKind.NotPermitted` to an errno in `os_io_errno`. With that temporary patch, all packages passed `blood check --all-errors`, core tests passed **208/208**, host+ffi tests passed **35/35**, and both the native CLI and C11 cdylib built successfully on Blood 0.0.28.
- **Recommended:** adopt as an opt-in **tier-2 JS plugin tier** (`descriptor_type: "js"` / script bundle), not a replacement for declarative descriptors. It cleanly covers Hitomi (Range binary reads, SHA-256, binary tree/nozomi parsing, `galleryinfo`/`gg.js` parsing, computed image URLs) without adding Hitomi-specific server code.
- **Still required on the Redspine side:** plugin runner/API contract, vendoring + pin, a Redspine `ps.Host.fetch` bridge over existing `redspine_egress` (allowlist/SSRF pinned/cookies/rate limits), optional minimal `ps.OsAbi` for randomness, worker-process isolation, image-proxy AVIF sniff + Referer headers, plugin cache/storage, and tests. No VM blocker remains.

## Checked version and evidence

- Repo: `anomalyco/psychoscript`, default branch `dev`, MIT, **952★ / 46 forks / 123 open issues**, created 2026-11-13, pushed 2026-12-30 `[V]`.
- Latest release: **v0.22.0** (2026-12-28T05:20:46Z); checked clone HEAD `aebf7d674d4c1467d543d125d1b00e3827797ac8` (2026-12-28) `[V]`.
- Release cadence is fast (v0.16.0 on Dec 9 → v0.22.0 on Dec 28); upstream changed Blood target from 0.0.18 → 0.0.23 during that window `[V]`.
- `blood/psychoscript/deps.sh` now stages public `pkg/regex` + `pkg/verify` from `anomalyco/blood` tag `v0.0.23` (pinned commit `f3fc22cb0beab5bef698feaf274a7d472deb61af`); no private repo dependency remains `[V]`.
- Local test on pinned Blood 0.0.28 (temporary clone under `/tmp/opencode/psychoscript`):
  - `blood check --all-errors` all four packages: OK after adding `std.sys.IoKind.NotPermitted => 1i64` in host `os_io_errno`.
  - `blood test psychoscript/src/`: **208/208** passed.
  - `blood test psychoscript/host/src/ psychoscript/ffi/src/`: **35/35** passed.
  - `blood build ps_cli.main` and `ps.ffi.entry --cdylib` both succeeded; CLI eval and cdylib + generated C header built (4.6 MB `.so`).
  - `build.sh` itself refused at `blood load --stage-only` due to the temporary dirty patch; the underlying build commands were run directly `[V]`.

## Architecture relevant to Redspine

- `psychoscript` core: **`caps: []`, zero FFI**, pure-Blood compiler/VM/GC/snapshots; 67 files / ~4.3 MB (196 files total including tests/host/ffi/cli, ~100k lines with deps).
- `psychoscript.host`: pure-Blood `std.sys.*` OS layer (`Fs, Env, Random, Process, Net`), `ps.run*`.
- `psychoscript.ffi`: optional C11 cdylib/ABI (34 `ps_*` entry points); not needed for in-server pure-Blood embedding.
- In-process embedding API: `ps.run_pure*` / `ps.run_with_os`, `ps.compile_script`, `ps.Compiled`/`CodeStore`, snapshots, sessions, host callbacks via `ps.Host` service and `ps.OsAbi` service.
- `ps.Host.fetch(req: ps.FetchRequest) -> ps.FetchResponse` takes method/url/headers/binary body and returns status/headers/**binary body**. Std `fetch` calls this before any OS transport, making it the correct seam to route through Redspine egress (HTTPS force, SSRF + pinned sockaddr, per-source cookies, allowlist, caps, rate limits) instead of std.sys.Net.
- Built-in std includes: `fetch` (custom headers, redirects, `arrayBuffer`/`bytes`/`blob`, streaming reader), `crypto.subtle.digest` SHA-1/256/384/512, typed arrays/DataView, JSON, RegExp, AbortController, zip, TextEncoder/Decoder, secrets with redaction.
- Limits: `timeout_ms`, `slice_ms`, `max_steps`, `max_heap_bytes`, `max_objects`, `max_strings`, `max_output_bytes`, `max_result_bytes`, `max_array_length`, `max_value_depth`, `max_source_bytes`; hostile/fuzz tests included.
- Caveat for integration: enabling std via `ps.Std` sets `http_restricted=false`/`http_deny_private_ips=false` in the pure run path. If we supply `ps.Host.fetch`, our bridge must own all URL/allowlist/SSRF checks; use `ps.NoOs` (fs/env/process fail closed) and provide randomness via a narrow `ps.OsAbi` if needed.

## Hitomi mapping

- Nozomi files: `fetch(url, {headers: {Range: 'bytes=...'}}).arrayBuffer()`, parse with `DataView.getUint32(offset, false)`.
- Search terms: `crypto.subtle.digest('SHA-256', ...)` first 4 bytes; binary node range requests + big-endian parse in JS.
- `galleries/<id>.js`: strip `var galleryinfo = ` prefix + `JSON.parse`.
- `gg.js`: parse `o`/case map/`b` with regex, cache via host KV or per-run; compute image URLs in JS.
- Images: returned URLs need Referer/Origin; add per-source image headers + AVIF sniff to Redspine image proxy (host-side, independent of VM).

## Costs / risks

- Pre-1.0 fast-moving upstream (frequent releases and breaking changes); vendor a pinned source copy and track upgrades deliberately.
- Vendoring adds ~100k lines / several MB of source + tests and `pkg/regex`; expect build-time/binary-size impact to measure in server package.
- Untrusted JS still needs defense in depth: run execution in the existing isolated worker-subprocess pattern (Landlock/time/memory caps), no host filesystem/process access, narrow `ps.Host.fetch` allowlist + per-run HTTP/byte budget, script size cap, signature/versioning for opt-in plugins.
- `std.fetch` has its own minimal HTTP/1.1 client when no Host.fetch is hooked; do not use that path in Redspine or it would bypass Redspine egress pinning.
- Need to design plugin API/SDK + storage/cache + packaging and test fixture harness; not free, but no longer blocked on VM capabilities.


## Prototype validation (P1 spike)

- Built standalone spike at `spikes/p1-psychoscript/`: vendored `psychoscript` v0.22.0 core (no host/FFI packages needed for embedding) + `pkg/regex` source + a copy of Redspine egress; custom `ps.Host` layer routes `fetch()` through `redspine_egress.https_request` (allowlist, `block_private: true`, per-run request/byte budget, logging).
- `blood check` OK; offline tests **4/4**; `p1.main` built and ran on Blood 0.0.28.
- Offline mock test validated Range/Referer header forwarding, binary 206 `arrayBuffer` body, `DataView` big-endian parsing, and `crypto.subtle.digest('SHA-256')` under `ps.run_pure`/NoOs.
- Live Hitomi probe: nozomi Range 206 (`bytes 0-99/699892`), gallery JS parsed, `gg.js` parsed (including case→subdomain offset mapping; `gg.js` rotates, so the probe matched `case imageId` rather than only the default `o`), derived image URL fetched 200 as 244,357-byte `image/avif`; 4 requests took ~3.1s cold with **~3 ms VM overhead**; blocked-host probe was refused with 0 requests. See `spikes/p1-psychoscript/RESULTS.md`.
- Conclusion: embedded PsychoScript + Redspine `ps.Host.fetch` bridge is viable and cheap at runtime; productionization still needs generic JS plugin contract/storage/cache/worker isolation/image-proxy headers+AVIF.
