# P1 prototype results — PsychoScript v0.22.0 embedded in Blood 0.0.28

**Date:** 2026-12-30  
**Toolchain:** Blood 0.0.28 (`$HOME/.blood/bin/blood`)  
**Vendored VM:** `anomalyco/psychoscript` v0.22.0 core (`aebf7d67`, MIT), no host/FFI packages needed  
**Bridge:** custom `ps.Host` layer in `src/lib.blood` → `redspine_egress.https_request` (OpenSSL TLS, DNS-pinned public-only `block_private`)

## Verification

- `blood check`: **ok**
- `blood test src/p1_tests.blood`: **4/4 passed**
- `blood build p1.main -o bin/p1-probe`: **ok**

Offline tests verify:

- URL parsing requires HTTPS/port 443/no userinfo; exact and scoped `*.gold-usergeneratedcontent.net` allowlist rules reject suffix-lookalike, localhost and private literals.
- Pure VM executes typed arrays/DataView/JSON and `max_steps` terminates an infinite loop.
- Mock Host fetch receives `Range: bytes=0-3` and `Referer`, returns a 206 binary body (`arrayBuffer`), `DataView.getUint32(0,false)` gives 42, and `crypto.subtle.digest('SHA-256','abc')` gives first byte 186 under `ps.run_pure` with `ps.NoOs` (no OS capabilities).
- Fetch controller enforces `max_requests` and tracks bytes/time/log.

## Live Hitomi probe output

The probe script runs with `spec.std = Some(...)`, `ps.run_pure` (NoOs), limits
`timeout_ms=20s / max_steps=5M / max_heap=64MB / max_result=1MB`, and allowlist
`hitomi.la`, `ltn.gold-usergeneratedcontent.net`, `*.gold-usergeneratedcontent.net`.

Observed output (2026-12-30):

```text
hitomi-probe: DONE {"nozomi_status":206,"nozomi_range":"bytes 0-99/699892",
  "ids":[4443903,4443874,4443782,4443727],
  "gallery_status":200,"gallery_title":"Kage to Kage to. | The Two Introverts in the Shadow.",
  "gallery_type":"manga","gallery_files":45,
  "gg_status":200,"gg_bytes":21490,
  "common":"1798653602/","default_o":0,"sub_offset":1,"image_id":3447,
  "image_url":"https://a2.gold-usergeneratedcontent.net/1798653602/3447/6b572717a9d0eb35f4cb5548c39b662944764dbaf3236e92a971dd8142bc577d.avif",
  "image_status":200,"image_bytes":244357,
  "sha_prefix":"592c9432"}
hitomi-probe timing: total=3100 ms host_network=3097 ms vm_overhead=3 ms requests=4 bytes=274292
hitomi-probe fetch[0]: GET https://ltn.gold-usergeneratedcontent.net/index-english.nozomi
hitomi-probe fetch[1]: OK 206 bytes=100
hitomi-probe fetch[2]: GET https://ltn.gold-usergeneratedcontent.net/galleries/4443903.js
hitomi-probe fetch[3]: OK 200 bytes=8345
hitomi-probe fetch[4]: GET https://ltn.gold-usergeneratedcontent.net/gg.js
hitomi-probe fetch[5]: OK 200 bytes=21490
hitomi-probe fetch[6]: GET https://a2.gold-usergeneratedcontent.net/1798653602/3447/6b572717a9d0eb35f4cb5548c39b662944764dbaf3236e92a971dd8142bc577d.avif
hitomi-probe fetch[7]: OK 200 bytes=244357
blocked-probe: DONE BLOCKED:blocked: host not allowlisted: example.com
blocked-probe requests=0
```

The generated image URL was independently checked with curl as well: HTTP 200,
`image/avif`, 244,357 bytes with `Referer: https://hitomi.la/`.

## Findings

- **Works:** Range binary fetch, custom headers, JSONP-style gallery parsing, `gg.js` parsing,
  Hitomi hash→subdomain URL derivation, crypto.subtle SHA-256, typed arrays/DataView, binary
  image body, and `ps.run_pure` NoOs isolation all worked on Blood 0.0.28.
- **Overhead:** 4 network requests took ~3.1s cold including TLS/DNS; VM compile+script logic
  contributed ~3ms. Host I/O dominates; plugin logic cost is negligible at this size.
- **Security boundary:** `ps.run_pure` with `spec.std` does not give OS access (NoOs); the
  host bridge enforced allowlist and used `block_private: true`. The blocked probe made 0 requests
  and never opened a socket. A production runner should still execute in the existing isolated
  worker-subprocess pattern and add per-source cookies/image headers, KV cache, and script signing.
- **Packaging:** vendoring core+regex adds ~5 MB source here (tests stripped); upstream host package
  is not needed for embedding (and would need the `IoKind.NotPermitted` port for Blood 0.0.28).
- **Remaining production work:** generic plugin contract/API, storage/cache, redirects/cookies,
  worker isolation, image proxy Referer/AVIF, and full Hitomi search binary-tree logic.
