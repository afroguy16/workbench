#!/usr/bin/env bash
set -euo pipefail

# Author: Tari (Antigravity Agent) · Driver: Jonathan
# Starts an isolated persistent Chromium session with loopback-bound CDP and authenticated noVNC.

PROFILE_DIR="${BROWSER_PROFILE_DIR:-/data/profile}"
CDP_PORT="${CDP_PORT:-9222}"
NOVNC_BIND_HOST="${NOVNC_BIND_HOST:-127.0.0.1}"
NOVNC_PORT="${NOVNC_PORT:-6080}"
DISPLAY_NUM="${DISPLAY_NUM:-:99}"
DISPLAY_WIDTH="${DISPLAY_WIDTH:-1280}"
DISPLAY_HEIGHT="${DISPLAY_HEIGHT:-800}"
DISPLAY_DEPTH="${DISPLAY_DEPTH:-24}"
VNC_PASSWORD_FILE="${VNC_PASSWORD_FILE:-/run/secrets/vnc_password}"

if [[ "${NOVNC_BIND_HOST}" == "0.0.0.0" || "${NOVNC_BIND_HOST}" == "::" ]]; then
  echo "Refusing to bind noVNC to public wildcard address ${NOVNC_BIND_HOST}" >&2
  exit 1
fi

if [[ ! -s "${VNC_PASSWORD_FILE}" ]]; then
  echo "Missing or empty VNC_PASSWORD_FILE (${VNC_PASSWORD_FILE}); refusing unauthenticated start" >&2
  exit 1
fi

mkdir -p "${PROFILE_DIR}" /run/browser
chmod 0700 "${PROFILE_DIR}"

export DISPLAY="${DISPLAY_NUM}"
Xvfb "${DISPLAY_NUM}" -screen 0 "${DISPLAY_WIDTH}x${DISPLAY_HEIGHT}x${DISPLAY_DEPTH}" -nolisten tcp &
XVFB_PID=$!

trap 'kill -TERM "${XVFB_PID}" 2>/dev/null || true' EXIT INT TERM

# Store VNC password in a user-private file without passing it on the command line.
x11vnc -storepasswd "$(tr -d '\r\n' < "${VNC_PASSWORD_FILE}")" /run/browser/vnc.pass >/dev/null
chmod 0600 /run/browser/vnc.pass

x11vnc -display "${DISPLAY_NUM}" -localhost -rfbport 5900 -rfbauth /run/browser/vnc.pass -forever -shared -quiet &
websockify --web=/usr/share/novnc "${NOVNC_BIND_HOST}:${NOVNC_PORT}" 127.0.0.1:5900 &

exec chromium \
  --user-data-dir="${PROFILE_DIR}" \
  --remote-debugging-port="${CDP_PORT}" \
  --remote-debugging-address=127.0.0.1 \
  --no-first-run \
  --no-default-browser-check \
  --disable-dev-shm-usage \
  --disable-gpu \
  --window-size="${DISPLAY_WIDTH},${DISPLAY_HEIGHT}" \
  about:blank
