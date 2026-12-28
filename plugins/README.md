# Redspine Opt-In Source Plugins

These declarative HTML source descriptors are **not** bundled into the server or enabled by default. Install only the sources you want via **Options → Sources (plugins) → + Add source** (single-line minified JSON) or `POST /api/v1/sources`.

| File | Site | Media kind | Descriptor type |
|---|---|---|---|
| `asura-scans.json` | `asuracomic.net` | `manga` | `html` |
| `novgo-net.json` | `novgo.net` | `light_novel` | `html` |

## Installing via API

```bash
curl -X POST http://127.0.0.1:8080/api/v1/sources \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer <TOKEN>' \
  --data @plugins/asura-scans.json
```

All newly installed plugins default to `enabled: false`. Toggle them on in **Options → Sources (plugins)** or via `PATCH /api/v1/sources/{id}` with `{"enabled": true}`.

## Notes & Limits
- **HTTPS-only + strict allowlist:** Every request enforces `https://`, blocks loopback/RFC1918/link-local/private IPv6 hosts, and checks the source's `allowed_hosts`.
- **Site layout drift:** Selectors reflect documented public URL/DOM patterns and may need adjustment if either site changes its markup or class names.
- **Bot protection:** Sites behind Cloudflare/JavaScript challenges or CAPTCHAs cannot be fetched by the declarative HTTP runner (Redspine does not bypass challenges).
- **Light novel chapter content:** `novgo-net.json` extracts chapter paragraph text from `#chapter-content p` (aligned with WebToEpub/LNReader references). Full text-chapter ingestion into EPUB assets is a follow-up step beyond page-image listing.
