#!/usr/bin/env bash
# Regenerates the test-only TLS fixtures used by packages/egress tests.
# These keys/certs are throwaway test material, never used outside local tests.
set -euo pipefail
mkdir -p "$(dirname "$0")/../fixtures"
cd "$(dirname "$0")/../fixtures"
mkdir -p tls
cd tls
rm -f *.key *.csr *.crt *.srl *.ext
openssl ecparam -name prime256v1 -genkey -noout -out ca.key
openssl req -x509 -new -key ca.key -subj "/CN=Sanguine Test CA" -days 3650 \
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -out ca.crt 2>/dev/null
cat > san.ext <<'EXT'
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:localhost,IP:127.0.0.1
EXT
cat > other.ext <<'EXT'
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:other.example
EXT
for name in server expired wronghost; do
  openssl ecparam -name prime256v1 -genkey -noout -out "$name.key"
  if [ "$name" = "wronghost" ]; then subj="/CN=other.example"; else subj="/CN=localhost"; fi
  openssl req -new -key "$name.key" -subj "$subj" -out "$name.csr" 2>/dev/null
done
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 365 \
  -extfile san.ext -out server.crt 2>/dev/null
openssl x509 -req -in expired.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -not_before 20200101000000Z -not_after 20200102000000Z \
  -extfile san.ext -out expired.crt 2>/dev/null
openssl x509 -req -in wronghost.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 365 \
  -extfile other.ext -out wronghost.crt 2>/dev/null
openssl ecparam -name prime256v1 -genkey -noout -out selfsigned.key
openssl req -x509 -new -key selfsigned.key -subj "/CN=localhost" -days 365 \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" -out selfsigned.crt 2>/dev/null
rm -f *.csr *.srl *.ext
ls -l