#!/usr/bin/env bash
set -euo pipefail

TIMEOUT_SECONDS="${WAIT_TIMEOUT_SECONDS:-60}"
INTERVAL_SECONDS="${WAIT_INTERVAL_SECONDS:-2}"

VALKEY_HOST="${VALKEY_HOST:-127.0.0.1}"
VALKEY_PORT="${VALKEY_PORT:-6379}"
POSTGRES_HOST="${POSTGRES_HOST:-127.0.0.1}"
POSTGRES_PORT="${POSTGRES_PORT:-5432}"
SQS_HOST="${SQS_HOST:-127.0.0.1}"
SQS_PORT="${SQS_PORT:-4566}"

wait_for_tcp() {
  local name="$1"
  local host="$2"
  local port="$3"
  local deadline=$((SECONDS + TIMEOUT_SECONDS))

  while (( SECONDS < deadline )); do
    if python3 - "$host" "$port" <<'PY'
import socket
import sys

host = sys.argv[1]
port = int(sys.argv[2])
with socket.create_connection((host, port), timeout=1.0):
    pass
PY
    then
      echo "Ready: ${name} (${host}:${port})"
      return 0
    fi
    sleep "$INTERVAL_SECONDS"
  done

  echo "Error: timed out waiting for ${name} (${host}:${port}) after ${TIMEOUT_SECONDS}s." >&2
  return 1
}

wait_for_tcp "Valkey" "$VALKEY_HOST" "$VALKEY_PORT"
wait_for_tcp "PostgreSQL" "$POSTGRES_HOST" "$POSTGRES_PORT"
wait_for_tcp "SQS emulator" "$SQS_HOST" "$SQS_PORT"
