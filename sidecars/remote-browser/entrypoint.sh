#!/usr/bin/env bash
set -euo pipefail

# Author: Tari (Antigravity Agent) · Driver: Jonathan
# Updated 26 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: made runtime paths injectable for isolated behavior tests.
# Starts an isolated persistent Chromium session with loopback-bound CDP and authenticated noVNC.

PROFILE_DIR="${BROWSER_PROFILE_DIR:-/data/profile}"
CDP_PORT="${CDP_PORT:-9222}"
INTERNAL_CDP_PORT="${INTERNAL_CDP_PORT:-9223}"
NOVNC_BIND_HOST="${NOVNC_BIND_HOST:-127.0.0.1}"
NOVNC_PORT="${NOVNC_PORT:-6080}"
INTERNAL_NOVNC_PORT="${INTERNAL_NOVNC_PORT:-6081}"
BRIDGE_FORWARD="${BRIDGE_FORWARD:-1}"
DISPLAY_NUM="${DISPLAY_NUM:-:99}"
DISPLAY_WIDTH="${DISPLAY_WIDTH:-1280}"
DISPLAY_HEIGHT="${DISPLAY_HEIGHT:-800}"
DISPLAY_DEPTH="${DISPLAY_DEPTH:-24}"
VNC_PASSWORD_FILE="${VNC_PASSWORD_FILE:-/run/secrets/vnc_password}"
DISPLAY_SOCKET_DIR="${DISPLAY_SOCKET_DIR:-/tmp/.X11-unix}"
RUNTIME_DIR="${RUNTIME_DIR:-/run/browser}"

if [[ "${NOVNC_BIND_HOST}" == "0.0.0.0" || "${NOVNC_BIND_HOST}" == "::" ]]; then
  echo "Refusing to bind noVNC to public wildcard address ${NOVNC_BIND_HOST}" >&2
  exit 1
fi

if [[ ! -s "${VNC_PASSWORD_FILE}" ]]; then
  echo "Missing or empty VNC_PASSWORD_FILE (${VNC_PASSWORD_FILE}); refusing unauthenticated start" >&2
  exit 1
fi

mkdir -p "${PROFILE_DIR}" "${RUNTIME_DIR}"
chmod 0700 "${PROFILE_DIR}"

export DISPLAY="${DISPLAY_NUM}"
DISPLAY_SOCKET="${DISPLAY_SOCKET_DIR}/X${DISPLAY_NUM#:}"
rm -f "${DISPLAY_SOCKET}"

Xvfb "${DISPLAY_NUM}" -screen 0 "${DISPLAY_WIDTH}x${DISPLAY_HEIGHT}x${DISPLAY_DEPTH}" -nolisten tcp &
XVFB_PID=$!

PIDS=("${XVFB_PID}")
cleanup() {
  for pid in "${PIDS[@]}"; do
    kill -TERM "${pid}" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

# Wait for Xvfb socket readiness before launching x11vnc.
xvfb_ready=0
for _ in $(seq 1 50); do
  if ! kill -0 "${XVFB_PID}" 2>/dev/null; then
    echo "Xvfb exited unexpectedly before becoming ready on ${DISPLAY_NUM}" >&2
    exit 1
  fi
  if [[ -S "${DISPLAY_SOCKET}" ]]; then
    xvfb_ready=1
    break
  fi
  sleep 0.1
done
if [[ "${xvfb_ready}" -ne 1 ]]; then
  echo "Timed out waiting for Xvfb socket ${DISPLAY_SOCKET}" >&2
  exit 1
fi

# Write VNC password to a user-private file without passing it in process arguments.
python3 - <<'PY'
import os
import sys
from pathlib import Path

pw = Path(os.environ["VNC_PASSWORD_FILE"]).read_text(encoding="utf-8").strip("\r\n")
if not pw:
    raise SystemExit("VNC_PASSWORD_FILE is empty")
if len(pw) > 8:
    sys.stderr.write(
        "Warning: classic RFB VNC passwords are truncated to 8 characters by x11vnc; "
        "use <= 8 characters to avoid silent truncation.\n"
    )
Path(os.environ.get("RUNTIME_DIR", "/run/browser"), "vnc.pass").write_text(pw + "\n", encoding="utf-8")
PY
chmod 0600 "${RUNTIME_DIR}/vnc.pass"

x11vnc -display "${DISPLAY_NUM}" -localhost -rfbport 5900 -passwdfile "${RUNTIME_DIR}/vnc.pass" -forever -shared -quiet &
PIDS+=("$!")

if [[ "${BRIDGE_FORWARD}" == "1" ]]; then
  # Keep Chromium and websockify bound to container loopback while forwarding bridge-published ports.
  websockify --web=/usr/share/novnc "127.0.0.1:${INTERNAL_NOVNC_PORT}" 127.0.0.1:5900 &
  PIDS+=("$!")
  socat "TCP-LISTEN:${NOVNC_PORT},bind=0.0.0.0,fork,reuseaddr" "TCP:127.0.0.1:${INTERNAL_NOVNC_PORT}" &
  PIDS+=("$!")
  socat "TCP-LISTEN:${CDP_PORT},bind=0.0.0.0,fork,reuseaddr" "TCP:127.0.0.1:${INTERNAL_CDP_PORT}" &
  PIDS+=("$!")
  CDP_LISTEN_PORT="${INTERNAL_CDP_PORT}"
else
  websockify --web=/usr/share/novnc "${NOVNC_BIND_HOST}:${NOVNC_PORT}" 127.0.0.1:5900 &
  PIDS+=("$!")
  CDP_LISTEN_PORT="${CDP_PORT}"
fi

exec chromium \
  --no-sandbox \
  --user-data-dir="${PROFILE_DIR}" \
  --remote-debugging-port="${CDP_LISTEN_PORT}" \
  --remote-debugging-address=127.0.0.1 \
  --no-first-run \
  --no-default-browser-check \
  --disable-dev-shm-usage \
  --disable-gpu \
  --window-size="${DISPLAY_WIDTH},${DISPLAY_HEIGHT}" \
  about:blank
