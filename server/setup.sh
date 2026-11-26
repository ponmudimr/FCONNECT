#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEVICES_FILE="${FCONNECT_DEVICES_FILE:-${SCRIPT_DIR}/devices.json}"
DEVICE_NAME="${1:-me}"

if ! command -v openssl >/dev/null 2>&1; then
  echo "Error: openssl is required to generate tokens." >&2
  exit 1
fi

if [[ ! "${DEVICE_NAME}" =~ ^[A-Za-z0-9._-]{1,64}$ ]]; then
  echo "Error: device name must be 1-64 characters of [A-Za-z0-9._-]." >&2
  exit 1
fi

TOKEN="$(openssl rand -hex 24)"

# Create or update devices.json atomically with mode 600.
umask 077
python3 - "${DEVICES_FILE}" "${DEVICE_NAME}" "${TOKEN}" <<'PY'
import json
import os
import sys
from pathlib import Path

devices_path = Path(sys.argv[1])
device_name = sys.argv[2]
token = sys.argv[3]

data = {}
if devices_path.exists():
    content = devices_path.read_text(encoding="utf-8").strip()
    if content:
        data = json.loads(content)
        if not isinstance(data, dict):
            raise SystemExit(f"Error: {devices_path} is not a JSON object.")

data[device_name] = token
tmp_path = devices_path.with_suffix(".json.tmp")
fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as fh:
    json.dump(data, fh, indent=2, sort_keys=True)
    fh.write("\n")
os.chmod(tmp_path, 0o600)
os.replace(tmp_path, devices_path)
os.chmod(devices_path, 0o600)
PY

chmod 600 "${DEVICES_FILE}"

# Detect Tailscale IPv4 and MagicDNS hostname if available.
TS_IP=""
TS_DNS=""
if command -v tailscale >/dev/null 2>&1; then
  TS_IP="$(tailscale ip -4 2>/dev/null | head -n 1 || true)"
  TS_DNS="$(tailscale status --json 2>/dev/null | python3 -c '
import json, sys
try:
    s = json.load(sys.stdin)
    dns = s.get("Self", {}).get("DNSName", "").rstrip(".")
    print(dns)
except Exception:
    pass
' 2>/dev/null || true)"
fi

echo "============================================================"
echo "FCONNECT device configured"
echo "============================================================"
echo "Devices file : ${DEVICES_FILE} (mode 600)"
echo "Device name  : ${DEVICE_NAME}"
echo "Bearer token : ${TOKEN}"
if [[ -n "${TS_DNS}" ]]; then
  echo "Server URL   : http://${TS_DNS}:8000  (recommended MagicDNS)"
fi
if [[ -n "${TS_IP}" ]]; then
  echo "Tailscale IP : http://${TS_IP}:8000"
fi
echo "============================================================"
echo "Paste the Device name, Server URL, and Bearer token into the FCONNECT Android app."
echo "Keep ${DEVICES_FILE} private and never commit it to git."
