#!/usr/bin/env bash
# Seed and run the gap_collect graph for an existing resume-builder session.
# The session row is the user + job description pair; load_session reads both.
#
# Usage:
#   ./scripts/invoke-gap-collect.sh <user-id> <session-id>
#
# Reads SERVICE_SECRET, SESSION_JWT_SECRET, and JD_GRAPH_HTTP_PORT from the
# environment, then from repo-root shared.env for any that are unset.
# JD extraction for that session must already be done.
#
# Writes create.json, accept.json, and thread.json under
# scripts/gap-collect-results/<timestamp>_<session-id>/.
# GAP_COLLECT_TIMEOUT_SECONDS (default 600) bounds the poll for a finished run.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

usage() {
  echo "usage: ./scripts/invoke-gap-collect.sh <user-id> <session-id>" >&2
  exit 2
}

if [[ $# -ne 2 ]]; then
  usage
fi

USER_ID="$1"
SESSION_ID="$2"
if [[ -z "${USER_ID}" || -z "${SESSION_ID}" ]]; then
  usage
fi

env_file_value() {
  local key="$1" file="$2" line
  [[ -f "${file}" ]] || return 0
  line="$(grep -E "^${key}=" "${file}" | tail -n 1 || true)"
  printf '%s' "${line#*=}"
}

SHARED_ENV="${ROOT}/shared.env"
SERVICE_SECRET="${SERVICE_SECRET:-$(env_file_value SERVICE_SECRET "${SHARED_ENV}")}"
SESSION_JWT_SECRET="${SESSION_JWT_SECRET:-$(env_file_value SESSION_JWT_SECRET "${SHARED_ENV}")}"
JD_GRAPH_HTTP_PORT="${JD_GRAPH_HTTP_PORT:-$(env_file_value JD_GRAPH_HTTP_PORT "${SHARED_ENV}")}"
JD_GRAPH_HTTP_PORT="${JD_GRAPH_HTTP_PORT:-8088}"

if [[ -z "${SERVICE_SECRET}" || -z "${SESSION_JWT_SECRET}" ]]; then
  echo "error: SERVICE_SECRET and SESSION_JWT_SECRET must be set or present in ${SHARED_ENV}" >&2
  exit 1
fi

# 0.0.0.0 is the bind address, not a client host.
BASE="http://127.0.0.1:${JD_GRAPH_HTTP_PORT}"
TIMEOUT="${GAP_COLLECT_TIMEOUT_SECONDS:-600}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
SAFE_SESSION="$(printf '%s' "${SESSION_ID}" | tr -c 'A-Za-z0-9._-' '_')"
OUT_DIR="${ROOT}/scripts/gap-collect-results/${STAMP}_${SAFE_SESSION}"
mkdir -p "${OUT_DIR}"

write_response() {
  local raw="$1" http="$2" dest="$3"
  RAW_PATH="${raw}" HTTP_STATUS="${http}" DEST_PATH="${dest}" python3 - <<'PY'
import json, os, pathlib
raw = pathlib.Path(os.environ["RAW_PATH"]).read_text()
try:
    body = json.loads(raw)
except json.JSONDecodeError:
    body = {"raw": raw}
doc = {"http_status": int(os.environ["HTTP_STATUS"]), "body": body}
pathlib.Path(os.environ["DEST_PATH"]).write_text(json.dumps(doc, indent=2) + "\n")
PY
}

REQUEST_BODY="$(USER_ID="${USER_ID}" SESSION_ID="${SESSION_ID}" python3 - <<'PY'
import json, os
print(json.dumps({
    "graph_id": "gap_collect",
    "sub": f"user:{os.environ['USER_ID']}",
    "context": {"session_id": os.environ["SESSION_ID"]},
}))
PY
)"

CREATE_HTTP="$(curl -sS -o "${OUT_DIR}/create.raw" -w '%{http_code}' -X POST "${BASE}/threads" \
  -H "Content-Type: application/json" \
  -H "X-Service-Secret: ${SERVICE_SECRET}" \
  -d "${REQUEST_BODY}")"
write_response "${OUT_DIR}/create.raw" "${CREATE_HTTP}" "${OUT_DIR}/create.json"
rm -f "${OUT_DIR}/create.raw"

if [[ "${CREATE_HTTP}" != "200" ]]; then
  echo "error: POST /threads returned ${CREATE_HTTP}; see ${OUT_DIR}/create.json" >&2
  exit 1
fi

THREAD_ID="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["body"]["thread_id"])' "${OUT_DIR}/create.json")"

TOKEN="$(
  SUB="user:${USER_ID}" THREAD_ID="${THREAD_ID}" SESSION_JWT_SECRET="${SESSION_JWT_SECRET}" python3 - <<'PY'
import base64, hashlib, hmac, json, os, time, uuid

def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

now = int(time.time())
header = b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
payload = b64(json.dumps({
    "sub": os.environ["SUB"],
    "thread_id": os.environ["THREAD_ID"],
    "graph_id": "gap_collect",
    "jti": str(uuid.uuid4()),
    "iat": now,
    "exp": now + 7200,
}, separators=(",", ":")).encode())
signing = f"{header}.{payload}".encode()
sig = b64(hmac.new(os.environ["SESSION_JWT_SECRET"].encode(), signing, hashlib.sha256).digest())
print(f"{header}.{payload}.{sig}")
PY
)"

ACCEPT_HTTP="$(curl -sS -o "${OUT_DIR}/accept.raw" -w '%{http_code}' -X POST "${BASE}/threads/${THREAD_ID}/async" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{}')"
write_response "${OUT_DIR}/accept.raw" "${ACCEPT_HTTP}" "${OUT_DIR}/accept.json"
rm -f "${OUT_DIR}/accept.raw"

if [[ "${ACCEPT_HTTP}" != "202" ]]; then
  echo "error: POST /threads/${THREAD_ID}/async returned ${ACCEPT_HTTP}; see ${OUT_DIR}/accept.json" >&2
  exit 1
fi

deadline=$((SECONDS + TIMEOUT))
phase=""
complete=0
while true; do
  THREAD_HTTP="$(curl -sS -o "${OUT_DIR}/thread.raw" -w '%{http_code}' \
    -H "Authorization: Bearer ${TOKEN}" \
    "${BASE}/threads/${THREAD_ID}")"
  write_response "${OUT_DIR}/thread.raw" "${THREAD_HTTP}" "${OUT_DIR}/thread.json"
  rm -f "${OUT_DIR}/thread.raw"

  read -r complete phase < <(python3 -c 'import json,sys; body=json.load(open(sys.argv[1]))["body"]; print(int(bool(body.get("complete"))), body.get("phase") or "")' "${OUT_DIR}/thread.json")

  if [[ "${complete}" == "1" || "${phase}" == "failed" || "${THREAD_HTTP}" != "200" ]]; then
    break
  fi
  if (( SECONDS >= deadline )); then
    echo "error: gap_collect did not finish within ${TIMEOUT}s; see ${OUT_DIR}/thread.json" >&2
    exit 1
  fi
  sleep 2
done

echo "thread_id=${THREAD_ID}"
echo "results=${OUT_DIR}"
if [[ "${complete}" != "1" ]]; then
  echo "error: gap_collect finished with phase=${phase:-unknown} http=${THREAD_HTTP}" >&2
  exit 1
fi
