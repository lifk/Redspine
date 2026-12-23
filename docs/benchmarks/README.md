# Synthetic benchmarks

`scripts/benchmark.sh` builds the current Blood server + Web wasm bundle and runs a
deterministic, isolated benchmark against a temporary SQLite database on loopback.
It uses only Python 3 standard library modules and never contacts the network.

```bash
# build + run (~10-20s)
scripts/benchmark.sh

# reuse an existing build/bench/redspine-server
BENCH_SKIP_BUILD=1 scripts/benchmark.sh

# smaller/faster run
scripts/benchmark.sh --works 80 --iterations 25 --concurrent-requests 120
```

It seeds a synthetic catalog through the public API (default 300 works, every tenth
with rich edition metadata), then measures:

- artifact sizes (server binary, `surface.wasm`, total Web bundle, host/render/stylesheet files, optional Android debug APK)
- startup-to-health time
- idle, post-seed, mean/peak sampled RSS and peak `VmHWM`
- load-phase CPU seconds/utilization and total wall time
- sequential p50/p95/p99/max/mean latency with error counts for health, list, FTS search, work detail, reading overview, cached and uncached metadata lookup (offline fixture mode), and work creation
- concurrent read throughput and latency at the configured concurrency

Each run writes:

- `docs/benchmarks/synthetic-latest.md` — human-readable report
- `docs/benchmarks/synthetic-latest.json` — raw metrics for comparing versions

Pass `--label` to tag a run (for example `--label m24-amazon-goodreads`) or
`--json-out` / `--markdown-out` to write elsewhere. Compare results across commits by
running the script on each version and diffing the JSON.
