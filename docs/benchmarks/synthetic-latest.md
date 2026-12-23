# Redspine synthetic benchmark

- Generated: 2026-12-23T23:13:54Z
- Commit: `1f54a98-dirty`
- Platform: Linux 7.3.6-2-cachyos x86_64
- Server binary: `/home/luis/Projects/sanguine/build/bench/redspine-server`
- Synthetic catalog: 300 works (60 timed samples/endpoint, 8 concurrent clients)

## Binary and asset sizes

| Artifact | Bytes | Size |
|---|---:|---:|
| server_binary | 9822776 | 9.37 MiB |
| web_bundle_total | 1937071 | 1.85 MiB |
| surface_wasm | 1705101 | 1.63 MiB |
| host_js | 95570 | 93.33 KiB |
| render_js | 42721 | 41.72 KiB |
| admin_css | 23790 | 23.23 KiB |
| index_html | 2173 | 2.12 KiB |
| android_debug_apk | 5632500 | 5.37 MiB |

## Memory and CPU

| Metric | Value |
|---|---:|
| Startup to health (ms) | 102.78 |
| Idle RSS (MiB) | 28.3 |
| RSS after seeding (MiB) | 31.92 |
| Peak VmHWM (MiB) | 96.2 |
| Mean sampled RSS (MiB) | 33.06 |
| Max sampled RSS (MiB) | 94.87 |
| CPU time total (s) | 5.23 |
| Load-phase CPU (s) | 1.53 |
| Load-phase wall (s) | 1.607 |
| Load-phase CPU utilization (%) | 95.23 |
| Total wall time (s) | 5.444 |

## Feature timings (sequential)

| Operation | n | p50 ms | p95 ms | p99 ms | max ms | mean ms | errors |
|---|---:|---:|---:|---:|---:|---:|---:|
| health | 60 | 0.037 | 0.045 | 0.047 | 0.052 | 0.038 | 0 |
| works_list_200 | 60 | 5.805 | 6.673 | 6.927 | 8.113 | 5.975 | 0 |
| catalog_search | 60 | 5.266 | 6.213 | 6.778 | 6.891 | 5.037 | 0 |
| work_detail | 60 | 3.025 | 3.109 | 3.133 | 3.211 | 3.032 | 0 |
| reading_overview | 60 | 3.021 | 3.186 | 3.264 | 3.334 | 3.041 | 0 |
| metadata_lookup_cached | 60 | 1.64 | 1.85 | 2.136 | 3.143 | 1.708 | 0 |
| metadata_lookup_miss | 25 | 1.766 | 3.187 | 3.845 | 3.845 | 2.267 | 0 |
| create_work | 40 | 6.837 | 8.128 | 11.033 | 11.033 | 7.094 | 0 |
| metadata_lookup_cached_after_writes | 30 | 1.635 | 1.75 | 1.779 | 1.779 | 1.632 | 0 |

## Concurrent read throughput

- Requests: 320, concurrency: 8, wall: 1.427 s
- Throughput: **224.2 req/s** (errors: 0)
- Latency: p50 31.117 ms, p95 62.231 ms, p99 66.332 ms

## Raw JSON

```json
{
  "after_seed_rss_mb": 31.92,
  "commit": "1f54a98-dirty",
  "concurrency": 8,
  "concurrent_requests": 320,
  "cpu_total_s": 5.23,
  "idle_rss_mb": 28.3,
  "iterations": 60,
  "label": "m24-amazon-goodreads",
  "load_cpu_percent": 95.23,
  "load_cpu_s": 1.53,
  "load_wall_s": 1.607,
  "max_sampled_rss_mb": 94.87,
  "mean_rss_mb": 33.06,
  "peak_hwm_mb": 96.2,
  "platform": "Linux 7.3.6-2-cachyos x86_64",
  "python": "3.14.10",
  "rss_samples": 107,
  "server_bin": "/home/luis/Projects/sanguine/build/bench/redspine-server",
  "sizes": {
    "admin_css": 23790,
    "android_debug_apk": 5632500,
    "host_js": 95570,
    "index_html": 2173,
    "render_js": 42721,
    "server_binary": 9822776,
    "surface_wasm": 1705101,
    "web_bundle_total": 1937071
  },
  "startup_ms": 102.78,
  "throughput": {
    "concurrency": 8,
    "errors": 0,
    "latency": {
      "count": 320,
      "max_ms": 70.345,
      "mean_ms": 32.001,
      "min_ms": 5.629,
      "p50_ms": 31.117,
      "p95_ms": 62.231,
      "p99_ms": 66.332
    },
    "requests": 320,
    "requests_per_second": 224.2,
    "wall_s": 1.427
  },
  "timestamp_utc": "2026-12-23T23:13:54Z",
  "timings": {
    "catalog_search": {
      "count": 60,
      "errors": 0,
      "max_ms": 6.891,
      "mean_ms": 5.037,
      "min_ms": 3.613,
      "p50_ms": 5.266,
      "p95_ms": 6.213,
      "p99_ms": 6.778
    },
    "create_work": {
      "count": 40,
      "errors": 0,
      "max_ms": 11.033,
      "mean_ms": 7.094,
      "min_ms": 6.567,
      "p50_ms": 6.837,
      "p95_ms": 8.128,
      "p99_ms": 11.033
    },
    "health": {
      "count": 60,
      "errors": 0,
      "max_ms": 0.052,
      "mean_ms": 0.038,
      "min_ms": 0.035,
      "p50_ms": 0.037,
      "p95_ms": 0.045,
      "p99_ms": 0.047
    },
    "metadata_lookup_cached": {
      "count": 60,
      "errors": 0,
      "max_ms": 3.143,
      "mean_ms": 1.708,
      "min_ms": 1.597,
      "p50_ms": 1.64,
      "p95_ms": 1.85,
      "p99_ms": 2.136
    },
    "metadata_lookup_cached_after_writes": {
      "count": 30,
      "errors": 0,
      "max_ms": 1.779,
      "mean_ms": 1.632,
      "min_ms": 1.513,
      "p50_ms": 1.635,
      "p95_ms": 1.75,
      "p99_ms": 1.779
    },
    "metadata_lookup_miss": {
      "count": 25,
      "errors": 0,
      "max_ms": 3.845,
      "mean_ms": 2.267,
      "min_ms": 1.68,
      "p50_ms": 1.766,
      "p95_ms": 3.187,
      "p99_ms": 3.845
    },
    "reading_overview": {
      "count": 60,
      "errors": 0,
      "max_ms": 3.334,
      "mean_ms": 3.041,
      "min_ms": 2.959,
      "p50_ms": 3.021,
      "p95_ms": 3.186,
      "p99_ms": 3.264
    },
    "work_detail": {
      "count": 60,
      "errors": 0,
      "max_ms": 3.211,
      "mean_ms": 3.032,
      "min_ms": 2.964,
      "p50_ms": 3.025,
      "p95_ms": 3.109,
      "p99_ms": 3.133
    },
    "works_list_200": {
      "count": 60,
      "errors": 0,
      "max_ms": 8.113,
      "mean_ms": 5.975,
      "min_ms": 5.711,
      "p50_ms": 5.805,
      "p95_ms": 6.673,
      "p99_ms": 6.927
    }
  },
  "total_wall_s": 5.444,
  "web_dir": "/home/luis/Projects/sanguine/packages/web/web",
  "works": 300
}
```

