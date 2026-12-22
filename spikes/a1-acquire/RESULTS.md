# A1 — Optional Blood acquisition helper skeleton (spike results)

**Date:** 2026-12-22 · **Toolchain:** Blood v0.0.19 (`/tmp/opencode/blood-bin/v0.0.19/blood`, commit `#5e13f0cd`) · **Scope:** `/home/luis/Projects/sanguine/spikes/a1-acquire/` only. No git commands, no live IRC/network connections; all E2E traffic is loopback `127.0.0.1`.

## Question

Can the optional IRC/DCC acquisition-helper logic be written in Blood v0.0.19, pass a local mock-server suite with strict DCC policy and safe archive extraction, and produce a staged quarantine artifact without using unaudited `pkg/tls`?

**Answer: yes for the plaintext helper logic and mock E2E.** IRC line/CTCP/NAMES/result/DCC parsing, honest `Sanguine 0.0.19` CTCP VERSION, search/echo pacer, DCC rejection policy with strict defaults, safe `pkg/zip` extraction, and a real Blood client against a Python loopback mock IRC server + DCC sender all pass. TLS (`G-ACQ-TLS`, OpenSSL FFI) is intentionally not implemented here.

## Files

| Path | Purpose |
|---|---|
| `package.blood`, `package.lock` | Blood package `spike_acquire`, entry `spike_acquire.main`, pinned `zip 0.1.0` (ref `v0.0.19`, commit `2d107f137191…`) |
| `protocol.blood` | Pure IRC line parser, CTCP VERSION reply (`Sanguine <version>`), PING/PONG, NAMES 353/366 tracker (elevated `~ & @ % +` vs regular), result-line parser (`!Server [ - ] [%hash%] Author - Title.ext ::INFO:: size`), DCC SEND parser, search/echo formatting, `Pacer` (search minimum 10 s), offered-name sanitizer |
| `policy.blood` | IPv4 classifier/rejection matrix, IPv4 integer/text parsing, `DccPolicy` (default strict; explicit `DccPolicy.loopback_test()`), nick/port/size/IP checks, deadlines and throughput-capped total timeout |
| `extract.blood` | `pkg/zip`-based safe extraction: single allowed ebook extracted as generated `book.<ext>`; multi-file archive kept as `archive.zip`; traversal/absolute/backslash/dot/dir/symlink/empty/unsupported/bomb/oversize limits; SHA-256 helper |
| `client.blood` | Blood helper entry: NICK/USER/JOIN, 001/NAMES/PING/CTCP handling, `@search`, results DCC download, allowed-format selection, exact result echo, book DCC download (exact size, hash while reading, deadlines), raw save + safe extraction output events |
| `protocol_tests.blood`, `policy_tests.blood`, `extract_tests.blood` | 23 unit tests (protocol, rejection matrix, deadlines, generated zip fixtures) |
| `mock/mock_server.py` | Loopback mock IRC server + DCC sender (results txt and zip book), asserts search/echo/version/pong and exits `MOCK_OK` |
| `mock/make_fixtures.py`, `fixtures/` | Deterministic results list and single-`Dune.epub` zip fixture |
| `scripts/run_e2e.sh` | Runs positive mock E2E with `--test-loopback` and negative E2E proving default policy rejects loopback |

## Commands and outputs

```sh
export PATH=/tmp/opencode/blood-bin/v0.0.19:$PATH
cd /home/luis/Projects/sanguine/spikes/a1-acquire

blood check
# ok: check

blood test
# ok listed=0 picked=23 executed=8 passed=23 failed=0 skipped=0 refused=0 cached=15

blood build -o /tmp/opencode/a1-spike_acquire
# ok: built spike_acquire.main -> /tmp/opencode/a1-spike_acquire

python3 mock/make_fixtures.py
# fixtures written to .../fixtures
# fixtures/book_epub.txt  sha256 0e7d50a4fe645e24336298d5f1b0ae1463e39a3c96bea5759f7a5ba6848f211d
# fixtures/book.zip       sha256 17f903d47c6531ec270b6eeb97f3a0de7801b6d1e7c5e7535f19fef4a857124a
# fixtures/result_list.txt sha256 db8a7824909372e8eec6ea88c1aac0c17e96c2420177d3b4f898d3b24ae49999

./scripts/run_e2e.sh
# positive + negative E2E, exits 0; evidence below
```

`blood lint` exits `1` with 0 errors and style-only warnings/advice (64 warnings, 8 advice: `needless_clone` on string literals in tests/helpers, `silent_catch` on intentional parse-fallback catch-alls, three `unwired_export` helpers that only tests call). No correctness diagnostics.

### Unit test coverage (23 passed)

- **Protocol (9 tests):** IRC prefix/nick/command/params/trailing parsing; CTCP VERSION request detection and exact honest reply (asserts it does not contain `OpenBooks`); `PONG :token`; 353 chunking across lines, 366 completion, elevated/regular counts, duplicate-nick prefix updates, case-insensitive lookups; result parsing normal and `A.B.C` dotted title; `%hash%` author prefix stripping; malformed result rejection; search/echo exact formatting; `Pacer.search` clamping to 10 s and wait/take boundaries; DCC quoted/unquoted/optional-token parsing and malformed rejection; filename sanitation.
- **Policy (6 tests):** full IPv4 classification matrix; IPv4 text/int roundtrip; default rejects loopback while `loopback_test()` only adds loopback and still rejects private/link-local/multicast; sender/port/size/IP rejection matrix and explicit allow-list; custom port window and invalid policy settings; deadlines/throughput cap.
- **Extraction (7 tests):** deflated epub extraction to generated `book.epub`; stored pdf; multi-file archive kept as `archive.zip`; traversal/absolute/backslash/dot paths; directory entries (trailing slash and DOS attr) and Unix symlink attr; unsupported `.exe`, empty archive, corrupt/zip handling; bomb ratio, oversized entry, entry count, archive size, aggregate uncompressed cap; direct allowed/disallowed plain download.

## DCC policy matrix

Default `DccPolicy`: ports `1024–65535`, max bytes `67,108,864`, connect timeout `10 s`, idle read timeout `30 s`, total `min(300 s, 30 s + ceil(size/4096) s)`, `test_allow_loopback = false`.

| Check | Accept | Reject (`DccReject`) |
|---|---|---|
| Sender nick | Present in channel NAMES **and** (`elevated` with `~ & @ % +` **or** owner explicit allow-list) | `SenderNotInChannel`, `SenderNotElevated` |
| IPv4 class | `Public` (e.g. `8.8.8.8`, `1.1.1.1`, `93.184.216.34`, `172.32.0.1`, `100.63.255.255`, `100.128.0.0`) | `IpNotPublic` with class: `Unspecified` (`0/8`), `Loopback` (`127/8`), `Private` (`10/8`, `172.16/12`, `192.168/16`), `LinkLocal` (`169.254/16`), `CarrierGradeNat` (`100.64/10`), `Multicast` (`224/4`), `Broadcast` (`255.255.255.255`), `Reserved` (`240/4`, `192.0.0/24`, `192.0.2/24`, `192.88.99/24`, `198.18/15`, `198.51.100/24`, `203.0.113/24`) |
| Port | `min_port <= port <= max_port` (default 1024–65535 inclusive) | `PortOutOfRange` (0, 80, 1023, 65536, outside custom 2000–3000); bad config `BadPolicy` |
| Size | `1 <= size <= max_bytes` | `SizeZero`, `SizeTooLarge` (max + 1) |
| Filename | Metadata only; sanitized basename (path separators/control/leading dots stripped, 180-byte cap); generated output name | Parser rejects empty/control names; extractor always writes `book.<ext>` or `archive.zip` |
| Policy config | `min_port >= 1024`, `min <= max`, non-zero cap/timeouts | `BadPolicy` |
| Test-only option | `DccPolicy.loopback_test()` / client `--test-loopback` allows `127/8` only | Default policy still rejects `127.0.0.1` (verified in negative E2E); loopback option does not allow private/link-local/multicast |

## Archive extraction limits and behaviour

- Uses `pkg/zip` (`Archive.from_bytes_with`, `Archive.entries`, `Archive.bytes_at`); no external unzip, no path from the archive or DCC filename is used for output names.
- Defaults: archive ≤ 32 MiB, entries ≤ 128, per-entry ≤ 32 MiB, total declared uncompressed ≤ 64 MiB, total/archive compression ratio ≤ 100:1; on top of `pkg/zip`'s own bounds (entry count/archive/entry/aggregate caps, actual inflate cap, CRC-32, stored/deflate only, no encryption/split, no NUL/duplicate names, ZIP64 supported).
- Rejects absolute paths, backslashes, empty/`.`/`..` components, trailing `/`, control/NUL bytes, DOS directory attributes, Unix directory/symlink/non-regular file types, empty archives, unsupported single-file extensions, non-zip magic claims handled as corrupt zip (`Zip`).
- Single allowed entry (`epub`, `pdf`, `cbz` by default): decoded, verified by `pkg/zip`, written to `<request>/extracted/book.<ext>` with SHA-256 returned.
- Multi-file archive: validated for safety/bombs then kept whole at `<request>/extracted/archive.zip` (never peeled).
- Non-zip plain download: accepted only if offered extension is allowed (content sniffing/DRM/EPUB validation belongs to the downstream ingest job, not this spike helper).

## Mock E2E evidence

`./scripts/run_e2e.sh` starts `mock/mock_server.py` on `127.0.0.1:0` (port written to a file) and runs `blood run spike_acquire.main -- 127.0.0.1 <port> '#ebooks' Sanguine search dune <out> --test-loopback`.

Positive run client output (work directory `/tmp/opencode/a1-e2e.h1kwU2`):

```text
EVENT names_complete channel=#ebooks elevated=3 regular=2 users=5
EVENT search_sent query=dune
EVENT pong token=mock-ping-1
EVENT version_reply to=helper version=Sanguine 0.0.19
EVENT results_offer sender=bookserver name=Sanguine_results_for_dune.txt size=176 ip=127.0.0.1 port=33419
EVENT results_downloaded bytes=176 sha256=db8a7824909372e8eec6ea88c1aac0c17e96c2420177d3b4f898d3b24ae49999
EVENT results_parsed ok=2 bad=1
EVENT selected server=bookserver author=Author One title=Dune ext=epub size=12345
EVENT echo_sent raw=!bookserver Author One - Dune.epub ::INFO:: 12345
EVENT book_offer sender=bookserver name=Dune.epub size=201 ip=127.0.0.1 port=39209
EVENT book_downloaded bytes=201 sha256=17f903d47c6531ec270b6eeb97f3a0de7801b6d1e7c5e7535f19fef4a857124a
EVENT raw_saved path=/tmp/opencode/a1-e2e.h1kwU2/out/request-001/download.bin size=201 sha256=17f903d47c6531ec270b6eeb97f3a0de7801b6d1e7c5e7535f19fef4a857124a
EVENT extracted kind=single path=/tmp/opencode/a1-e2e.h1kwU2/out/request-001/extracted/book.epub entry=Dune.epub ext=epub size=89 sha256=0e7d50a4fe645e24336298d5f1b0ae1463e39a3c96bea5759f7a5ba6848f211d
E2E_OK
```

Mock server log confirms the wire exchange:

```text
MOCK <- NICK Sanguine\r\n
MOCK <- USER Sanguine 0 * :Sanguine 0.0.19\r\n
MOCK -> :mock.irc 001 Sanguine :Welcome to mock\r\n
MOCK <- JOIN #ebooks\r\n
MOCK -> :mock.irc 353 Sanguine = #ebooks :Sanguine @bookserver +helper regularuser %mod\r\n
MOCK -> :mock.irc 366 Sanguine #ebooks :End of /NAMES list.\r\n
MOCK -> :mock.irc PING :mock-ping-1\r\n
MOCK -> :helper!h@mock PRIVMSG Sanguine :<CTCP>VERSION<CTCP>\r\n
MOCK <- PRIVMSG #ebooks :@search dune\r\n
MOCK SEARCH_OK payload=@search dune
MOCK -> :bookserver!srv@mock PRIVMSG Sanguine :<CTCP>DCC SEND "Sanguine_results_for_dune.txt" 2130706433 33419 176<CTCP>\r\n
MOCK <- PONG :mock-ping-1\r\n
MOCK <- NOTICE helper :<CTCP>VERSION Sanguine 0.0.19<CTCP>\r\n
MOCK <- PRIVMSG #ebooks :!bookserver Author One - Dune.epub ::INFO:: 12345\r\n
MOCK ECHO_OK
MOCK -> :bookserver!srv@mock PRIVMSG Sanguine :<CTCP>DCC SEND "Dune.epub" 2130706433 39209 201<CTCP>\r\n
MOCK DCC_SENT label=results bytes=176 peer=127.0.0.1:54302
MOCK DCC_SENT label=book bytes=201 peer=127.0.0.1:59512
MOCK MOCK_OK
```

Extracted quarantine file: `request-001/extracted/book.epub`, 89 bytes, SHA-256 `0e7d50a4fe645e24336298d5f1b0ae1463e39a3c96bea5759f7a5ba6848f211d`; raw archive `request-001/download.bin`, 201 bytes, SHA-256 `17f903d47c6531ec270b6eeb97f3a0de7801b6d1e7c5e7535f19fef4a857124a`.

Negative E2E (same mock, **without** `--test-loopback`) exits nonzero before connecting to DCC:

```text
EVENT results_offer sender=bookserver name=Sanguine_results_for_dune.txt size=176 ip=127.0.0.1 port=34465
spike_acquire: DCC policy rejected offer: DccReject.IpNotPublic { class: IpClass.Loopback, ip: 127.0.0.1 }
DENY_OK default policy rejected loopback DCC offer
```

## Limitations / gaps

- **No live IRC/channel tests** and no bundled network/channel/bot/nick defaults; all evidence is the loopback mock. Result grammar and bot behaviour must be re-verified with upstream before shipping; this spike does not attempt to join the real channel.
- **TLS is design-only (G-ACQ-TLS).** The client is plain TCP for the loopback mock; no `pkg/tls` was used and there is no production TLS path yet. Per design, `acquire-worker` needs OpenSSL (or equivalent audited) FFI inside `packages/ffi` with certificate validation and no plaintext fallback.
- **Only IPv4 DCC SEND is supported** (`ipv4-int` field); any non-integer/IPv6-style offer fails parsing (`BadIp`), so IPv6 unique-local/link-local/multicast addresses are rejected at parse rather than classified.
- **SHA-256 uses `std.crypto.Sha256`, which is unaudited in Blood v0.0.19.** It is used here only for content evidence/hash recording; production content-addressing should follow the project's crypto policy.
- **Results-file handling is plain UTF-8 text** (as in the mock `_results_for_dune.txt`). A zipped results-list DCC offer is not unwrapped by this client yet; the DCC download/policy path itself is shared, and result parsing rejects unknown `::INFO::`/extension lines without aborting.
- **Client is a single-flow spike**: one search/one download, no queue, RPC/IPC, cancellation, retry/reconnect, worker crash recovery, or `cancel/status/shutdown` commands. Timeouts for registration/NAMES/offers are fixed at 5 s in this client; production timeouts (search 90 s target, offer wait, etc.) must be configurable. The E2E echo uses a 250 ms command pacer; search spacing enforces the 10 s minimum in `Pacer.search`, and the CLI sends only one search.
- **No content sniff/DRM/EPUB validation in this helper**: it trusts `pkg/zip` for ZIP integrity and uses extension allow-listing for direct files; downstream `ingest.analyze` must still sniff structure, parse OPF/spine, detect DRM, and reject fixed-layout/CBZ/MOBI per doc 06 §2.2. Multi-file archives are kept, not inspected for executables (kept archive is never served/executed; downstream policy applies).
- **Parser assumptions:** trailing IRC params are identified by `" :"`; middle params split on spaces; NAMES handles 353/366 only; CTCP VERSION is single-line; result grammar requires `!server ... - title.ext ::INFO:: digits`, splits author/title at the first `" - "` after an optional leading `"- "`, strips one leading `%hash%` author token, and takes the last dot as extension; DCC filenames may be quoted (spaces allowed) or unquoted (no spaces), with an optional fifth token ignored. Non-UTF-8 IRC lines are dropped to empty by the line buffer rather than decoded with a charset.
- **Archive scope:** ZIP only (`pkg/zip`); no RAR/7z/CBR/EPUB-specific container checks beyond ZIP. Directory entries and symlinks are rejected even in otherwise-accepted multi-file archives (stricter than OpenBooks' single-file rule).
- **`blood lint`** reports style warnings only (see above); `blood check`, `blood test` (23/23), and `blood build` pass.