# Redspine synthetic benchmark

- Generated: 2026-12-23T23:15:52Z
- Commit: `91ca050`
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
| Startup to health (ms) | 104.01 |
| Idle RSS (MiB) | 28.22 |
| RSS after seeding (MiB) | 31.94 |
| Peak VmHWM (MiB) | 95.47 |
| Mean sampled RSS (MiB) | 33.63 |
| Max sampled RSS (MiB) | 96.93 |
| CPU time total (s) | 5.19 |
| Load-phase CPU (s) | 1.5 |
| Load-phase wall (s) | 1.637 |
| Load-phase CPU utilization (%) | 91.62 |
| Total wall time (s) | 5.43 |

## Feature timings (sequential)

| Operation | n | p50 ms | p95 ms | p99 ms | max ms | mean ms | errors |
|---|---:|---:|---:|---:|---:|---:|---:|
| health | 60 | 0.037 | 0.044 | 0.045 | 0.048 | 0.038 | 0 |
| works_list_200 | 60 | 5.916 | 7.18 | 9.458 | 10.702 | 6.208 | 0 |
| catalog_search | 60 | 5.164 | 5.609 | 6.68 | 7.2 | 4.887 | 0 |
| work_detail | 60 | 3.084 | 3.29 | 3.909 | 5.236 | 3.155 | 0 |
| reading_overview | 60 | 3.057 | 4.123 | 4.514 | 5.798 | 3.246 | 0 |
| metadata_lookup_cached | 60 | 1.672 | 2.131 | 2.77 | 3.169 | 1.726 | 0 |
| metadata_lookup_miss | 25 | 1.704 | 1.746 | 1.822 | 1.822 | 1.677 | 0 |
| create_work | 40 | 6.825 | 8.558 | 11.647 | 11.647 | 7.109 | 0 |
| metadata_lookup_cached_after_writes | 30 | 1.69 | 1.749 | 1.766 | 1.766 | 1.693 | 0 |

## Concurrent read throughput

- Requests: 320, concurrency: 8, wall: 1.41 s
- Throughput: **226.89 req/s** (errors: 0)
- Latency: p50 30.456 ms, p95 62.342 ms, p99 65.168 ms

## Raw JSON

```json
{
  "after_seed_rss_mb": 31.94,
  "commit": "91ca050",
  "concurrency": 8,
  "concurrent_requests": 320,
  "cpu_total_s": 5.19,
  "idle_rss_mb": 28.22,
  "iterations": 60,
  "label": "m24-amazon-goodreads",
  "load_cpu_percent": 91.62,
  "load_cpu_s": 1.5,
  "load_wall_s": 1.637,
  "max_sampled_rss_mb": 96.93,
  "mean_rss_mb": 33.63,
  "peak_hwm_mb": 95.47,
  "platform": "Linux 7.3.6-2-cachyos x86_64",
  "python": "3.14.10",
  "rss_samples": 106,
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
  "startup_ms": 104.01,
  "throughput": {
    "concurrency": 8,
    "errors": 0,
    "latency": {
      "count": 320,
      "max_ms": 65.726,
      "mean_ms": 31.604,
      "min_ms": 5.721,
      "p50_ms": 30.456,
      "p95_ms": 62.342,
      "p99_ms": 65.168
    },
    "requests": 320,
    "requests_per_second": 226.89,
    "wall_s": 1.41
  },
  "timestamp_utc": "2026-12-23T23:15:52Z",
  "timings": {
    "catalog_search": {
      "count": 60,
      "errors": 0,
      "max_ms": 7.2,
      "mean_ms": 4.887,
      "min_ms": 3.562,
      "p50_ms": 5.164,
      "p95_ms": 5.609,
      "p99_ms": 6.68
    },
    "create_work": {
      "count": 40,
      "errors": 0,
      "max_ms": 11.647,
      "mean_ms": 7.109,
      "min_ms": 6.629,
      "p50_ms": 6.825,
      "p95_ms": 8.558,
      "p99_ms": 11.647
    },
    "health": {
      "count": 60,
      "errors": 0,
      "max_ms": 0.048,
      "mean_ms": 0.038,
      "min_ms": 0.035,
      "p50_ms": 0.037,
      "p95_ms": 0.044,
      "p99_ms": 0.045
    },
    "metadata_lookup_cached": {
      "count": 60,
      "errors": 0,
      "max_ms": 3.169,
      "mean_ms": 1.726,
      "min_ms": 1.549,
      "p50_ms": 1.672,
      "p95_ms": 2.131,
      "p99_ms": 2.77
    },
    "metadata_lookup_cached_after_writes": {
      "count": 30,
      "errors": 0,
      "max_ms": 1.766,
      "mean_ms": 1.693,
      "min_ms": 1.6,
      "p50_ms": 1.69,
      "p95_ms": 1.749,
      "p99_ms": 1.766
    },
    "metadata_lookup_miss": {
      "count": 25,
      "errors": 0,
      "max_ms": 1.822,
      "mean_ms": 1.677,
      "min_ms": 1.525,
      "p50_ms": 1.704,
      "p95_ms": 1.746,
      "p99_ms": 1.822
    },
    "reading_overview": {
      "count": 60,
      "errors": 0,
      "max_ms": 5.798,
      "mean_ms": 3.246,
      "min_ms": 2.998,
      "p50_ms": 3.057,
      "p95_ms": 4.123,
      "p99_ms": 4.514
    },
    "work_detail": {
      "count": 60,
      "errors": 0,
      "max_ms": 5.236,
      "mean_ms": 3.155,
      "min_ms": 3.027,
      "p50_ms": 3.084,
      "p95_ms": 3.29,
      "p99_ms": 3.909
    },
    "works_list_200": {
      "count": 60,
      "errors": 0,
      "max_ms": 10.702,
      "mean_ms": 6.208,
      "min_ms": 5.799,
      "p50_ms": 5.916,
      "p95_ms": 7.18,
      "p99_ms": 9.458
    }
  },
  "total_wall_s": 5.43,
  "web_dir": "/home/luis/Projects/sanguine/packages/web/web",
  "works": 300
}
```

