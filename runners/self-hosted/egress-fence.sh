#!/usr/bin/env bash
# Author: Dapo (Antigravity Agent) · Driver: Jonathan
# Idempotent network egress fence for an isolated Docker bridge runner network.
# Blocks runner containers from reaching the host interface, loopback, link-local,
# CGNAT, and RFC 1918 private networks while allowing outbound DNS and HTTPS (443/tcp).
set -euo pipefail

ACTION=""
NETWORK="gha_runner_net"
SUBNET="172.30.0.0/24"
BRIDGE="br-gha-runner"
DRY_RUN=0

usage() {
  cat <<'EOF'
Usage: egress-fence.sh <apply|remove|status> [options]

Options:
  --network <name>   Docker bridge network name (default: gha_runner_net)
  --subnet <cidr>    Bridge IPv4 CIDR (default: 172.30.0.0/24)
  --bridge <iface>   Linux bridge interface name (default: br-gha-runner)
  --dry-run          Print commands without executing them
EOF
}

if [[ $# -lt 1 ]]; then
  usage >&2
  exit 2
fi

ACTION="$1"
shift

while [[ $# -gt 0 ]]; do
  case "$1" in
    --network)
      NETWORK="${2:?missing value for --network}"
      shift 2
      ;;
    --subnet)
      SUBNET="${2:?missing value for --subnet}"
      shift 2
      ;;
    --bridge)
      BRIDGE="${2:?missing value for --bridge}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ ! "${NETWORK}" =~ ^[a-zA-Z0-9_.-]+$ ]]; then
  echo "error: invalid network name: ${NETWORK}" >&2
  exit 2
fi
if [[ ! "${SUBNET}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+/[0-9]+$ ]]; then
  echo "error: invalid IPv4 CIDR subnet: ${SUBNET}" >&2
  exit 2
fi
if [[ ! "${BRIDGE}" =~ ^[a-zA-Z0-9_-]{1,15}$ ]]; then
  echo "error: invalid bridge interface name: ${BRIDGE}" >&2
  exit 2
fi

FWD_CHAIN="GHA_RUNNER_FWD"
IN_CHAIN="GHA_RUNNER_IN"

run_cmd() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    printf '%q ' "$@"
    printf '\n'
  else
    "$@"
  fi
}

ensure_network() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    run_cmd docker network create \
      --driver bridge \
      --subnet "${SUBNET}" \
      --opt "com.docker.network.bridge.name=${BRIDGE}" \
      --opt "com.docker.network.bridge.enable_icc=false" \
      "${NETWORK}"
    return
  fi

  if ! docker network inspect "${NETWORK}" >/dev/null 2>&1; then
    docker network create \
      --driver bridge \
      --subnet "${SUBNET}" \
      --opt "com.docker.network.bridge.name=${BRIDGE}" \
      --opt "com.docker.network.bridge.enable_icc=false" \
      "${NETWORK}" >/dev/null
  fi
}

apply_rules() {
  ensure_network

  if [[ "${DRY_RUN}" -eq 1 ]]; then
    run_cmd iptables -N "${FWD_CHAIN}"
    run_cmd iptables -F "${FWD_CHAIN}"
    run_cmd iptables -N "${IN_CHAIN}"
    run_cmd iptables -F "${IN_CHAIN}"
  else
    iptables -N "${FWD_CHAIN}" 2>/dev/null || true
    iptables -F "${FWD_CHAIN}"
    iptables -N "${IN_CHAIN}" 2>/dev/null || true
    iptables -F "${IN_CHAIN}"
  fi

  # Forward chain (container -> external networks / other bridges)
  run_cmd iptables -A "${FWD_CHAIN}" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
  for cidr in 127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do
    run_cmd iptables -A "${FWD_CHAIN}" -d "${cidr}" -j DROP
  done
  run_cmd iptables -A "${FWD_CHAIN}" -p udp --dport 53 -j RETURN
  run_cmd iptables -A "${FWD_CHAIN}" -p tcp --dport 53 -j RETURN
  run_cmd iptables -A "${FWD_CHAIN}" -p tcp --dport 443 -j RETURN
  run_cmd iptables -A "${FWD_CHAIN}" -j DROP

  # Input chain (container -> host loopback/gateway/host-bound services)
  run_cmd iptables -A "${IN_CHAIN}" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
  run_cmd iptables -A "${IN_CHAIN}" -j DROP

  # Attach idempotently to DOCKER-USER and INPUT
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    run_cmd iptables -I DOCKER-USER 1 -i "${BRIDGE}" -s "${SUBNET}" -j "${FWD_CHAIN}"
    run_cmd iptables -I INPUT 1 -i "${BRIDGE}" -s "${SUBNET}" -j "${IN_CHAIN}"
  else
    iptables -C DOCKER-USER -i "${BRIDGE}" -s "${SUBNET}" -j "${FWD_CHAIN}" 2>/dev/null \
      || iptables -I DOCKER-USER 1 -i "${BRIDGE}" -s "${SUBNET}" -j "${FWD_CHAIN}"
    iptables -C INPUT -i "${BRIDGE}" -s "${SUBNET}" -j "${IN_CHAIN}" 2>/dev/null \
      || iptables -I INPUT 1 -i "${BRIDGE}" -s "${SUBNET}" -j "${IN_CHAIN}"
  fi
}

remove_rules() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    run_cmd iptables -D DOCKER-USER -i "${BRIDGE}" -s "${SUBNET}" -j "${FWD_CHAIN}"
    run_cmd iptables -D INPUT -i "${BRIDGE}" -s "${SUBNET}" -j "${IN_CHAIN}"
    run_cmd iptables -F "${FWD_CHAIN}"
    run_cmd iptables -X "${FWD_CHAIN}"
    run_cmd iptables -F "${IN_CHAIN}"
    run_cmd iptables -X "${IN_CHAIN}"
    run_cmd docker network rm "${NETWORK}"
    return
  fi

  while iptables -C DOCKER-USER -i "${BRIDGE}" -s "${SUBNET}" -j "${FWD_CHAIN}" 2>/dev/null; do
    iptables -D DOCKER-USER -i "${BRIDGE}" -s "${SUBNET}" -j "${FWD_CHAIN}"
  done
  while iptables -C INPUT -i "${BRIDGE}" -s "${SUBNET}" -j "${IN_CHAIN}" 2>/dev/null; do
    iptables -D INPUT -i "${BRIDGE}" -s "${SUBNET}" -j "${IN_CHAIN}"
  done
  iptables -F "${FWD_CHAIN}" 2>/dev/null || true
  iptables -X "${FWD_CHAIN}" 2>/dev/null || true
  iptables -F "${IN_CHAIN}" 2>/dev/null || true
  iptables -X "${IN_CHAIN}" 2>/dev/null || true
  docker network rm "${NETWORK}" >/dev/null 2>&1 || true
}

status_rules() {
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    run_cmd iptables -S "${FWD_CHAIN}"
    run_cmd iptables -S "${IN_CHAIN}"
    run_cmd docker network inspect "${NETWORK}"
    return
  fi
  echo "=== ${FWD_CHAIN} ==="
  iptables -S "${FWD_CHAIN}" 2>&1 || echo "chain not present"
  echo "=== ${IN_CHAIN} ==="
  iptables -S "${IN_CHAIN}" 2>&1 || echo "chain not present"
  echo "=== DOCKER-USER jump ==="
  iptables -C DOCKER-USER -i "${BRIDGE}" -s "${SUBNET}" -j "${FWD_CHAIN}" 2>/dev/null && echo "attached" || echo "not attached"
  echo "=== INPUT jump ==="
  iptables -C INPUT -i "${BRIDGE}" -s "${SUBNET}" -j "${IN_CHAIN}" 2>/dev/null && echo "attached" || echo "not attached"
}

case "${ACTION}" in
  apply)
    apply_rules
    ;;
  remove)
    remove_rules
    ;;
  status)
    status_rules
    ;;
  *)
    echo "error: unknown action: ${ACTION}" >&2
    usage >&2
    exit 2
    ;;
esac
