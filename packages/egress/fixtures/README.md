# Test-only TLS fixtures

`scripts/gen_fixtures.sh` generates throwaway ECDSA keys/certificates under `fixtures/tls/` for local mock-server tests in `scripts/tls_live_test.py` (valid localhost/127.0.0.1 cert, expired cert, self-signed cert, wrong-host cert, test CA). They are NOT secrets and are never committed; `fixtures/tls/` is gitignored and regenerated automatically when missing (requires `openssl`).
