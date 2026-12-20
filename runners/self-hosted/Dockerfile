# Author: Dapo (Antigravity Agent) · Driver: Jonathan
# Hardened, non-root, multi-arch ephemeral GitHub Actions runner image.
FROM ubuntu:24.04

ARG TARGETARCH=arm64
ARG RUNNER_VERSION=2.339.1
ARG RUNNER_SHA256_X64=54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f
ARG RUNNER_SHA256_ARM64=e281e58381a03c67a5f4387b0323ac57c879e24872a46e14570b1ef0690f49d0
ARG NODE_MAJOR=22

ENV DEBIAN_FRONTEND=noninteractive \
    RUNNER_MANUALLY_TRAP_SIG=1 \
    ACTIONS_RUNNER_PRINT_LOG_TO_STDOUT=1

# Base tools, Python 3.12, Node 22, GitHub CLI, and GitHub Actions runner runtime libraries.
RUN apt-get update && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        curl \
        git \
        gnupg \
        jq \
        libicu74 \
        libkrb5-3 \
        libssl3 \
        openssh-client \
        python3 \
        python3-pip \
        python3-venv \
        tar \
        unzip \
        xz-utils \
        zlib1g \
    && mkdir -p /etc/apt/keyrings \
    && curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key \
        | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg \
    && echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_${NODE_MAJOR}.x nodistro main" \
        > /etc/apt/sources.list.d/nodesource.list \
    && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
        -o /etc/apt/keyrings/githubcli-archive-keyring.gpg \
    && chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
        > /etc/apt/sources.list.d/github-cli.list \
    && apt-get update && apt-get install -y --no-install-recommends \
        gh \
        nodejs \
    && rm -rf /var/lib/apt/lists/*

# Install uv globally so Python workflows do not need to download it on every run.
RUN pip3 install --no-cache-dir --break-system-packages uv

# Create unprivileged runner user (uid/gid 10001) and runner directory.
RUN groupadd -g 10001 runner \
    && useradd -u 10001 -g 10001 -m -d /home/runner -s /bin/bash runner \
    && mkdir -p /runner /runner/_work /runner/_diag \
    && chown -R 10001:10001 /runner /home/runner

# Download and verify the pinned GitHub Actions runner archive.
WORKDIR /runner
RUN set -eux; \
    case "${TARGETARCH}" in \
      amd64|x64) RUNNER_ARCH="x64"; EXPECTED_SHA="${RUNNER_SHA256_X64}" ;; \
      arm64|aarch64) RUNNER_ARCH="arm64"; EXPECTED_SHA="${RUNNER_SHA256_ARM64}" ;; \
      *) echo "Unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    ARCHIVE="actions-runner-linux-${RUNNER_ARCH}-${RUNNER_VERSION}.tar.gz"; \
    curl -fsSL -o "/tmp/${ARCHIVE}" \
      "https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/${ARCHIVE}"; \
    echo "${EXPECTED_SHA}  /tmp/${ARCHIVE}" | sha256sum -c -; \
    tar -xzf "/tmp/${ARCHIVE}" -C /runner; \
    rm -f "/tmp/${ARCHIVE}"; \
    chown -R 10001:10001 /runner

COPY --chown=10001:10001 entrypoint.sh /runner/entrypoint.sh
RUN chmod 0755 /runner/entrypoint.sh

USER 10001:10001
WORKDIR /runner
ENTRYPOINT ["/runner/entrypoint.sh"]
