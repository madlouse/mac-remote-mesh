#!/usr/bin/env bash
set -euo pipefail

# Read-only diagnostic probe for mac-remote-mesh.
# Safely inspects architecture, displays/HiDPI, Tailscale P2P/DERP/MTU,
# Clash Verge TUN exclusions, RustDesk (:21118), Sunshine (:47990), and SMB optimization.

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  cat << 'USAGE'
Usage: bash scripts/doctor-remote-mesh.sh

Read-only diagnostic probe for mac-remote-mesh. Never modifies files or stops services.
USAGE
  exit 0
fi

echo "=== mac-remote-mesh Read-Only Diagnostics ==="
ARCH="$(uname -m)"
echo "[INFO] Arch: ${ARCH} | macOS: $(sw_vers -productVersion 2>/dev/null || echo 'non-macOS')"

# 1. Displays & HiDPI status
if command -v system_profiler >/dev/null 2>&1; then
  DISPLAY_INFO="$(system_profiler SPDisplaysDataType 2>/dev/null || true)"
  ONLINE_CNT="$(echo "$DISPLAY_INFO" | grep -c "Online: Yes" || true)"
  echo "[INFO] Online displays: ${ONLINE_CNT}"
  if echo "$DISPLAY_INFO" | grep -qE "(UI Looks like:|2880 x 1800|Retina)"; then
    echo "[OK]   HiDPI Retina canvas detected."
  else
    echo "[WARN] Only standard 1x resolution detected (run with --headless-hidpi for 2x HiDPI on headless Macs)."
  fi
  if ioreg -lw0 2>/dev/null | grep -q "UURemoteServer"; then
    echo "[WARN] Legacy UURemoteServer virtual display driver is still active."
  fi
fi

# 2. Tailscale connectivity & MTU
APPLICATIONS_DIR="${MESH_APPS_DIR:-/Applications}"
TS_BIN=""
if [ -x "${APPLICATIONS_DIR}/Tailscale.app/Contents/MacOS/Tailscale" ]; then
  TS_BIN="${APPLICATIONS_DIR}/Tailscale.app/Contents/MacOS/Tailscale"
elif command -v tailscale >/dev/null 2>&1; then
  TS_BIN="$(command -v tailscale)"
fi

TS_IP=""
if [ -n "$TS_BIN" ]; then
  TS_IP="$("$TS_BIN" ip -4 2>/dev/null | head -n1 || true)"
  if [ -n "$TS_IP" ]; then
    echo "[OK]   Tailscale IPv4: <configured>"
  else
    echo "[WARN] Tailscale installed but not logged in / offline (sign in and rerun setup to populate Sunshine CSRF)."
  fi
  RELAY_PEERS="$("$TS_BIN" status 2>/dev/null | grep -c "relay" || true)"
  DIRECT_PEERS="$("$TS_BIN" status 2>/dev/null | grep -c "direct" || true)"
  echo "[INFO] Tailscale peers -> direct: ${DIRECT_PEERS}, relayed: ${RELAY_PEERS}"
  if [ "$RELAY_PEERS" -gt 0 ]; then
    echo "[WARN] One or more active peers are using DERP relay instead of direct P2P (check proxy TUN rules on BOTH sides)."
  fi
  NETMAP_STATUS="$("$TS_BIN" debug netmap 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
pf = d.get("PacketFilter")
pfr = d.get("PacketFilterRules")
if isinstance(pf, list) and len(pf) == 0 and not pfr:
    print("EMPTY")
elif (isinstance(pf, list) and len(pf) > 0) or pfr:
    print("ACTIVE")
' 2>/dev/null || true)"
  if [ "$NETMAP_STATUS" = "EMPTY" ]; then
    echo "[WARN] Tailscale ACL PacketFilter is empty (inbound traffic dropped; peers connecting to :21118 may hit 'error: reset by peer' — allow autogroup:member in https://console.tailscale.com/admin/acls/file)."
  elif [ "$NETMAP_STATUS" = "ACTIVE" ]; then
    echo "[OK]   Tailscale ACL PacketFilter active (inbound rules present)."
  fi
else
  echo "[WARN] Tailscale CLI not found."
fi

# 3. Clash Verge / Mihomo TUN checks
CV_DIR="$HOME/Library/Application Support/io.github.clash-verge-rev.clash-verge-rev"
if [ -d "$CV_DIR" ]; then
  python3 - "$CV_DIR" << 'PY'
from pathlib import Path
import re, sys

cv = Path(sys.argv[1])
for name in ("config.yaml", "clash-verge.yaml", "profiles/Merge.yaml"):
    p = cv / name
    if not p.exists():
        continue
    txt = p.read_text(encoding="utf-8", errors="replace")
    has_v4 = "100.64.0.0/10" in txt
    has_v6 = "fd7a:115c:a1e0::/48" in txt
    bad_fpm = bool(re.search(r"^find-process-mode:\s*(false|False|off|OFF|Off)\s*$", txt, re.MULTILINE))
    stale_hosts = False
    in_hosts = False
    for ln in txt.splitlines():
        if re.match(r"^hosts:\s*(#.*)?$", ln):
            in_hosts = True
            continue
        if in_hosts:
            if ln and not ln.startswith((" ", "\t")):
                in_hosts = False
            elif re.match(r"^\s+[^#\s'\"]+\.ts\.net['\"]?\s*:", ln):
                stale_hosts = True
                break
    if has_v4 and has_v6 and not bad_fpm and not stale_hosts:
        print(f"[OK]   Clash {name}: Tailscale exclusions present, find-process-mode safe, 0 stale .ts.net hosts.")
    else:
        print(f"[WARN] Clash {name}: v4={has_v4} v6={has_v6} unsafe_find_process_mode={bad_fpm} stale_ts_hosts={stale_hosts}")
PY
else
  echo "[INFO] Clash Verge directory not present."
fi

# 4. RustDesk direct server (:21118)
RD_TOML="$HOME/Library/Preferences/com.carriez.RustDesk/RustDesk2.toml"
if [ -f "$RD_TOML" ]; then
  if grep -q "direct-server = 'Y'" "$RD_TOML" && grep -q "direct-access-port = '21118'" "$RD_TOML"; then
    echo "[OK]   RustDesk2.toml: direct IP access (:21118) enabled."
  else
    echo "[WARN] RustDesk2.toml: missing direct-server='Y' or direct-access-port='21118'."
  fi
  if grep -Eq "local-ip-addr[[:space:]]*=[[:space:]]*['\"]?198\.18\." "$RD_TOML"; then
    echo "[WARN] RustDesk2.toml local-ip-addr points to Clash Fake-IP (198.18.x.x); connect explicitly via <tailscale-ip>:21118."
  fi
else
  echo "[WARN] RustDesk2.toml not initialized yet."
fi

if [ -f "/Library/LaunchDaemons/com.carriez.RustDesk_service.plist" ]; then
  echo "[OK]   Official system RustDesk LaunchDaemon detected (lockscreen input supported)."
else
  echo "[INFO] System RustDesk LaunchDaemon not enabled (for lockscreen unlock, enable service in RustDesk Settings)."
fi

if command -v lsof >/dev/null 2>&1; then
  if lsof -nP -iTCP:21118 -sTCP:LISTEN >/dev/null 2>&1; then
    echo "[OK]   RustDesk direct port :21118 is actively listening."
  else
    echo "[WARN] RustDesk port :21118 is not currently listening (enable direct IP access & service in RustDesk)."
  fi
fi

# 5. Sunshine (Apple Silicon host)
if [ "$ARCH" = "arm64" ]; then
  SUN_CONF="$HOME/.config/sunshine/sunshine.conf"
  if [ -f "$SUN_CONF" ]; then
    if grep -q "packetsize = 1024" "$SUN_CONF" && grep -q "vt_realtime = enabled" "$SUN_CONF"; then
      echo "[OK]   Sunshine: packetsize=1024 (Tailscale 1280 MTU safe) + vt_realtime=enabled."
    else
      echo "[WARN] Sunshine: missing packetsize=1024 or vt_realtime=enabled."
    fi
    if ! grep -q "fec_percentage = 20" "$SUN_CONF"; then
      echo "[WARN] Sunshine: missing fec_percentage=20 (recommended for Tailscale WAN packet-loss recovery)."
    fi
    if grep -q "csrf_allowed_origins" "$SUN_CONF"; then
      if [ -n "$TS_IP" ] && ! grep -q "https://${TS_IP}:47990" "$SUN_CONF"; then
        echo "[WARN] Sunshine: csrf_allowed_origins missing current Tailscale IP (rerun setup to add it)."
      else
        echo "[OK]   Sunshine: csrf_allowed_origins configured."
      fi
    else
      echo "[WARN] Sunshine: missing csrf_allowed_origins (Tailscale/LAN Web UI PIN pairing may hit HTTP 403)."
    fi
    if command -v lsof >/dev/null 2>&1 && lsof -nP -iTCP:47990 -sTCP:LISTEN >/dev/null 2>&1; then
      echo "[OK]   Sunshine Web UI port :47990 is actively listening."
    fi
  else
    echo "[INFO] Sunshine config not present (normal for --client-only laptops)."
  fi
fi

# 6. Display keepawake & SMB optimization
if [ -f "$HOME/Library/LaunchAgents/ai.home.display-keepawake.plist" ]; then
  echo "[OK]   Display keepawake LaunchAgent installed."
else
  echo "[INFO] Display keepawake LaunchAgent not installed (enabled automatically with --headless-hidpi or --prevent-sleep)."
fi

if defaults read com.apple.desktopservices DSDontWriteNetworkStores 2>/dev/null | grep -q "1"; then
  echo "[OK]   SMB optimization: DSDontWriteNetworkStores=true."
else
  echo "[WARN] DSDontWriteNetworkStores not enabled (SMB folders may feel sluggish over WAN)."
fi

echo "=== Diagnostics Complete ==="
