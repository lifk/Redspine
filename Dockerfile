# syntax=docker/dockerfile:1
FROM ubuntu:24.04 AS build
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential clang lld libsodium-dev libssl-dev libfreetype-dev libharfbuzz-dev \
      pkg-config openssl ca-certificates curl git xz-utils unzip zip python3 lsb-release gnupg software-properties-common \
    && curl -fsSL https://apt.llvm.org/llvm.sh -o /tmp/llvm.sh \
    && bash /tmp/llvm.sh 22 \
    && if [ -x /usr/bin/ld.lld-22 ]; then ln -sf /usr/bin/ld.lld-22 /usr/local/bin/ld.lld; fi \
    && rm -rf /var/lib/apt/lists/* /tmp/llvm.sh
ENV BLOOD_CC=clang-22
WORKDIR /src
# Install the pinned toolchain in its own layer so it survives source changes.
COPY .blood-version /src/.blood-version
RUN BLOOD_VERSION="$(cat .blood-version)" \
    && curl -fsSL "https://raw.githubusercontent.com/anomalyco/blood/v${BLOOD_VERSION}/tools/install/install.sh" -o /tmp/install-blood.sh \
    && sh /tmp/install-blood.sh --version "$BLOOD_VERSION" --root /opt/blood \
    && rm -f /tmp/install-blood.sh \
    && /opt/blood/bin/blood --version
COPY . .
ARG REDSPINE_VERSION_NAME=
ARG REDSPINE_COMMIT_COUNT=
RUN /opt/blood/bin/blood pkg fetch \
    && REDSPINE_VERSION_NAME="${REDSPINE_VERSION_NAME}" REDSPINE_COMMIT_COUNT="${REDSPINE_COMMIT_COUNT}" BLOOD_BIN=/opt/blood/bin/blood bash scripts/build-server.sh --release redspine_server.main -o /out/redspine-server \
    && /opt/blood/bin/blood build --release redspine_cli.backup.main -o /out/redspine-backup

FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      libsodium23 libssl3t64 ca-certificates python3 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home-dir /app --no-create-home redspine
WORKDIR /app
RUN mkdir -p /app/scripts
COPY --from=build /out/redspine-server /app/redspine-server
COPY --from=build /out/redspine-backup /usr/local/bin/redspine-backup
COPY packages/web/web /app/web
COPY scripts/calibre_import.py /app/scripts/calibre_import.py
RUN mkdir -p /data /backups && chown -R redspine:redspine /app /data /backups
USER redspine
ENV REDSPINE_DB=/data/redspine.db \
    REDSPINE_BLOB_DIR=/data/blobs \
    REDSPINE_WEB_DIR=/app/web \
    REDSPINE_BIND=0.0.0.0 \
    REDSPINE_PORT=8080
EXPOSE 8080
VOLUME ["/data", "/backups"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request; assert b'redspine' in urllib.request.urlopen('http://127.0.0.1:8080/api/v1/healthz', timeout=4).read()"
ENTRYPOINT ["/app/redspine-server"]