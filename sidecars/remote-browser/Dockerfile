# Author: Tari (Antigravity Agent) · Driver: Jonathan
FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    chromium \
    novnc \
    python3 \
    socat \
    websockify \
    x11vnc \
    xvfb \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 browser \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin browser \
    && mkdir -p /data/profile /run/browser \
    && chown -R 10001:10001 /data/profile /run/browser

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod 0755 /usr/local/bin/entrypoint.sh

USER 10001:10001
WORKDIR /home/browser

VOLUME ["/data/profile"]

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
