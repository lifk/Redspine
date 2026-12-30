# P1 — PsychoScript embedded source-plugin prototype

Question: can Redspine embed the pure-Blood PsychoScript VM (v0.22.0) and run a
Hitomi-like source script through a Redspine `ps.Host.fetch` bridge over the existing
OpenSSL egress guardrails?

This is a standalone spike workspace:

- `vendor/psychoscript/` — upstream `anomalyco/psychoscript` v0.22.0 core package
  (`aebf7d674d4c1467d543d125d1b00e3827797ac8`, MIT; see `LICENSE-psychoscript`), non-test sources only.
- `pkg/regex/` — vendored `pkg/regex` source from Blood v0.0.23 (MIT; `LICENSE-blood`).
- `vendor/egress/` — copy of Redspine `packages/egress` used as the egress bridge dependency
  so the spike stays self-contained.
- `src/lib.blood` — URL/allowlist guard, `P1FetchCtrl`, and the custom `ps.Host` layer
  (`P1Host`) whose `fetch` routes through `redspine_egress.https_request` with
  `block_private: true`, per-run request/byte limits, and a request log.
- `src/main.blood` — live Hitomi-style probe (nozomi Range → gallery JSON → gg.js →
  image URL → AVIF image fetch + SHA-256 digest) and an allowlist-block check.
- `src/p1_tests.blood` — offline tests (pure VM/typed arrays/max_steps, allowlist/URL parsing,
  mock Host.fetch with Range/binary/SHA-256, fetch budget).

Run from this directory:

```bash
$HOME/.blood/bin/blood check
$HOME/.blood/bin/blood test src/p1_tests.blood
$HOME/.blood/bin/blood build p1.main -o bin/p1-probe
./bin/p1-probe
```

See `RESULTS.md` for evidence and timings.
