#!/usr/bin/env bash
set -euo pipefail

# Zero-browser Sunshine PIN pairing helper for mac-remote-mesh.
# Reads the PIN shown in Moonlight, authenticates with Sunshine's local Web API
# on https://127.0.0.1:47990 using credentials stored in macOS Keychain (or env),
# and pairs the client cleanly from the terminal without CSRF or browser prompts.

KEYCHAIN_SERVICE="mac-remote-mesh-sunshine"
KEYCHAIN_ACCOUNT="admin"
API_BASE="${SUNSHINE_API_URL:-https://127.0.0.1:47990}"

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ] || [ $# -lt 1 ]; then
  cat << 'USAGE'
Usage: bash scripts/pair-sunshine-pin.sh <4-digit-PIN> [client-name]

Pairs a Moonlight client with local Sunshine via https://127.0.0.1:47990/api/pin
without opening a browser.

Credentials lookup order:
  1. Environment variables: SUNSHINE_USER / SUNSHINE_PASS
  2. macOS Keychain: service="mac-remote-mesh-sunshine", account="admin"

Examples:
  bash scripts/pair-sunshine-pin.sh 4829 MacBook-Pro
  SUNSHINE_PASS='your-password' bash scripts/pair-sunshine-pin.sh 4829 iPad-Pro
USAGE
  exit 0
fi

PIN="$1"
CLIENT_NAME="${2:-Moonlight-Client}"
SUN_USER="${SUNSHINE_USER:-$KEYCHAIN_ACCOUNT}"
SUN_PASS="${SUNSHINE_PASS:-}"

if [ -z "$SUN_PASS" ] && command -v security >/dev/null 2>&1; then
  SUN_PASS="$(security find-generic-password -a "$SUN_USER" -s "$KEYCHAIN_SERVICE" -w 2>/dev/null || true)"
fi

if [ -z "$SUN_PASS" ]; then
  echo "ERROR: Sunshine password not found in env (SUNSHINE_PASS) or Keychain ($KEYCHAIN_SERVICE)." >&2
  echo "Run setup first or pass SUNSHINE_PASS='...' bash scripts/pair-sunshine-pin.sh $PIN $CLIENT_NAME" >&2
  exit 1
fi

python3 - "$PIN" "$CLIENT_NAME" "$SUN_USER" "$SUN_PASS" "$API_BASE" << 'PY'
import base64
import json
import ssl
import sys
import urllib.error
import urllib.request

pin, name, user, password, api_base = sys.argv[1:6]
api_base = api_base.rstrip("/")
ctx = ssl._create_unverified_context()
auth = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
base_headers = {
    "Authorization": f"Basic {auth}",
    "Origin": api_base,
    "Accept": "application/json",
}

def req_json(method: str, path: str, body=None, extra_headers=None):
    hdrs = dict(base_headers)
    if extra_headers:
        hdrs.update(extra_headers)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{api_base}{path}", data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
        return json.loads(resp.read().decode("utf-8"))

# Check pending pairing request ID (Sunshine 2026+ uses pairing_id)
try:
    pending = req_json("GET", "/api/pin")
except urllib.error.HTTPError as exc:
    raise SystemExit(f"Failed to reach Sunshine /api/pin (HTTP {exc.code}): {exc.read().decode('utf-8', 'replace')}")
except urllib.error.URLError as exc:
    raise SystemExit(f"Cannot reach local Sunshine at {api_base} ({exc.reason}). Is Sunshine running on :47990?")

pairings = pending.get("pairings") or []
if not pairings:
    print("ℹ️  No active Moonlight PIN challenge reported by GET /api/pin; trying direct submission...")
    print("    (If pairing fails, click this Mac inside Moonlight first and keep the 4-digit PIN dialog open.)")
csrf_token = ""
try:
    csrf_resp = req_json("GET", "/api/csrf-token")
    csrf_token = csrf_resp.get("token") or csrf_resp.get("csrf_token") or ""
except Exception:
    pass

post_headers = {"X-CSRF-Token": csrf_token} if csrf_token else {}
payload = {"pin": pin, "name": name}
if pairings:
    payload["pairing_id"] = pairings[0].get("id", "")

try:
    res = req_json("POST", "/api/pin", payload, extra_headers=post_headers)
except urllib.error.HTTPError as exc:
    raise SystemExit(f"Pairing POST failed (HTTP {exc.code}): {exc.read().decode('utf-8', 'replace')}")

if res.get("status") is True:
    print(f"✅ Successfully paired '{name}' (PIN {pin}).")
else:
    raise SystemExit(f"❌ Pairing failed: {res}")
PY
