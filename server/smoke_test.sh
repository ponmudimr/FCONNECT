#!/usr/bin/env bash
set -euo pipefail

# End-to-end smoke test for a running FCONNECT server using curl.
# Usage:
#   ./smoke_test.sh <server_url> <bearer_token>
# Example:
#   ./smoke_test.sh http://fedora.tailnet.ts.net:8000 "$(jq -r .me devices.json)"

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <server_url> <bearer_token>" >&2
  echo "Example: $0 http://\$(tailscale ip -4 | head -n1):8000 <token>" >&2
  exit 1
fi

SERVER_URL="${1%/}"
TOKEN="$2"
TEST_ID="smoke-$(date +%s)"
TEST_TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

echo "[1/5] Checking unauthorized /health returns 401..."
STATUS="$(curl -sS -o /dev/null -w "%{http_code}" "${SERVER_URL}/health" -H "Authorization: Bearer wrong-token")"
if [[ "${STATUS}" != "401" ]]; then
  echo "FAIL: Expected 401 for wrong token, got ${STATUS}" >&2
  exit 1
fi
echo "  PASS (HTTP 401)"

echo "[2/5] Checking authorized /health returns 200..."
BODY="$(curl -sS -w "\n%{http_code}" "${SERVER_URL}/health" -H "Authorization: Bearer ${TOKEN}")"
STATUS="$(echo "${BODY}" | tail -n 1)"
JSON="$(echo "${BODY}" | sed '$d')"
if [[ "${STATUS}" != "200" ]]; then
  echo "FAIL: Expected 200 on /health, got ${STATUS}: ${JSON}" >&2
  exit 1
fi
echo "  PASS (HTTP 200: ${JSON})"

echo "[3/5] Sending new SMS via POST /sms..."
PAYLOAD="$(python3 -c 'import json,sys; print(json.dumps({"id": sys.argv[1], "sender": "+15550199", "ts": sys.argv[2], "body": "FCONNECT smoke test message"}))' "${TEST_ID}" "${TEST_TS}")"
BODY="$(curl -sS -w "\n%{http_code}" -X POST "${SERVER_URL}/sms" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d "${PAYLOAD}")"
STATUS="$(echo "${BODY}" | tail -n 1)"
JSON="$(echo "${BODY}" | sed '$d')"
if [[ "${STATUS}" != "200" ]]; then
  echo "FAIL: Expected 200 on POST /sms, got ${STATUS}: ${JSON}" >&2
  exit 1
fi
echo "  PASS (HTTP 200: ${JSON}) — you should see a desktop notification."

echo "[4/5] Re-sending same SMS ID to verify deduplication..."
BODY="$(curl -sS -w "\n%{http_code}" -X POST "${SERVER_URL}/sms" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d "${PAYLOAD}")"
STATUS="$(echo "${BODY}" | tail -n 1)"
JSON="$(echo "${BODY}" | sed '$d')"
if [[ "${STATUS}" != "200" ]] || [[ "${JSON}" != *'"duplicate":true'* && "${JSON}" != *'"duplicate": true'* ]]; then
  echo "FAIL: Expected duplicate=true on retry, got HTTP ${STATUS}: ${JSON}" >&2
  exit 1
fi
echo "  PASS (HTTP 200: ${JSON}) — no duplicate notification should appear."

echo "[5/5] Verifying wrong token on POST /sms returns 401..."
STATUS="$(curl -sS -o /dev/null -w "%{http_code}" -X POST "${SERVER_URL}/sms" \
  -H "Authorization: Bearer invalid-token" \
  -H "Content-Type: application/json" \
  -d "${PAYLOAD}")"
if [[ "${STATUS}" != "401" ]]; then
  echo "FAIL: Expected 401 on POST /sms with wrong token, got ${STATUS}" >&2
  exit 1
fi
echo "  PASS (HTTP 401)"

echo "All FCONNECT server smoke tests passed!"
