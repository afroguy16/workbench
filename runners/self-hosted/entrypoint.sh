#!/usr/bin/env bash
# Author: Dapo (Antigravity Agent) · Driver: Jonathan
set -euo pipefail

if [[ -z "${ENCODED_JIT_CONFIG:-}" ]]; then
  echo "error: ENCODED_JIT_CONFIG is required for ephemeral runner startup" >&2
  exit 2
fi

# Pass the single-use JIT configuration exclusively via Runner.Listener's native
# environment variable input (which Runner.Listener removes immediately on startup)
# so the JIT payload never appears in process command-line arguments.
export ACTIONS_RUNNER_INPUT_JITCONFIG="${ENCODED_JIT_CONFIG}"
unset ENCODED_JIT_CONFIG

# Keep large caches and tool downloads on the ephemeral disk-backed /runner volume
# so they do not consume container RAM under cgroup v2 tmpfs accounting.
export HOME="${HOME:-/home/runner}"
export TMPDIR="${TMPDIR:-/tmp}"
export RUNNER_TOOL_CACHE="/runner/_work/_tool"
export UV_CACHE_DIR="/runner/_work/.cache/uv"
export NPM_CONFIG_CACHE="/runner/_work/.cache/npm"
export PIP_CACHE_DIR="/runner/_work/.cache/pip"
export XDG_CACHE_HOME="/runner/_work/.cache/xdg"

mkdir -p \
  "${HOME}" \
  "${TMPDIR}" \
  /runner/_work \
  /runner/_diag \
  "${RUNNER_TOOL_CACHE}" \
  "${UV_CACHE_DIR}" \
  "${NPM_CONFIG_CACHE}" \
  "${PIP_CACHE_DIR}" \
  "${XDG_CACHE_HOME}"

exec /runner/bin/Runner.Listener run
