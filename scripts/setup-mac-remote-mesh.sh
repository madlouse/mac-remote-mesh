#!/usr/bin/env bash
set -euo pipefail

# mac-remote-mesh: Zero-subscription, Retina-sharp symmetric remote desktop & sharing setup for macOS.
# - Bootstraps Xcode Command Line Tools + Homebrew automatically if missing
# - Installs via `brew install --cask` / formula and auto-upgrades outdated installs
# - Protects active remote sessions from disruptive mid-session upgrades unless --force-upgrade
# - Pure Python 3 stdlib config patching (zero third-party Python deps), idempotent on arm64 & x86_64

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATCHER="${SCRIPT_DIR}/patch_mesh_configs.py"
DOCTOR="${SCRIPT_DIR}/doctor-remote-mesh.sh"

HEADLESS_HIDPI=0
HIDPI_RES="1440x900"
NETWORK_PROFILE="wan"
PREVENT_SLEEP=0
CLIENT_ONLY=0
CHECK_ONLY=0
NO_BREW_UPDATE=0
FORCE_UPGRADE=0
HOST_LABEL=""

APPLICATIONS_DIR="${MESH_APPS_DIR:-/Applications}"
SYSTEM_ROOT="${MESH_ROOT_DIR:-}"
BREW_BIN="${MESH_BREW_BIN:-}"
BREW_INSTALL_URL="${MESH_BREW_INSTALL_URL:-https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh}"
SKIP_PRIVACY_OPEN="${MESH_SKIP_OPEN:-0}"

while [ $# -gt 0 ]; do
  case "$1" in
    --headless-hidpi)
      HEADLESS_HIDPI=1
      shift
      ;;
    --hidpi-res)
      HIDPI_RES="${2:-1440x900}"
      shift 2
      ;;
    --network-profile)
      NETWORK_PROFILE="${2:-wan}"
      shift 2
      ;;
    --prevent-sleep)
      PREVENT_SLEEP=1
      shift
      ;;
    --client-only)
      CLIENT_ONLY=1
      shift
      ;;
    --no-brew-update)
      NO_BREW_UPDATE=1
      shift
      ;;
    --force-upgrade)
      FORCE_UPGRADE=1
      shift
      ;;
    --check)
      CHECK_ONLY=1
      shift
      ;;
    -h|--help)
      cat << 'USAGE'
Usage: bash scripts/setup-mac-remote-mesh.sh [options] [host-label]

Options:
  --headless-hidpi          Install/upgrade BetterDisplay, add hidden Login Item, and attach
                            a 2x HiDPI 16:10 virtual main display + caffeinate keepawake.
  --hidpi-res <WxH>         Logical HiDPI resolution (default: 1440x900 -> 2880x1800 2x).
  --network-profile <mode>  Moonlight client preset: wan (10 Mbps) or lan (35 Mbps). Default: wan.
  --prevent-sleep           Run pmset -a sleep 0 displaysleep 0 autorestart 1 womp 1 + keepawake (sudo).
  --client-only             Skip installing/starting Sunshine server on Apple Silicon laptops.
  --no-brew-update          Skip `brew update` refresh before checking outdated/installing packages.
  --force-upgrade           Allow upgrading RustDesk / Sunshine even during an active remote session.
  --check                   Run read-only diagnostics (scripts/doctor-remote-mesh.sh) and exit.
  -h, --help                Show this help message.
USAGE
      exit 0
      ;;
    -*)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
    *)
      if [ -z "$HOST_LABEL" ]; then
        HOST_LABEL="$1"
      else
        echo "Unknown extra argument: $1" >&2
        exit 2
      fi
      shift
      ;;
  esac
done

if [ "$CHECK_ONLY" -eq 1 ]; then
  exec bash "$DOCTOR"
fi

if [ "$NETWORK_PROFILE" != "wan" ] && [ "$NETWORK_PROFILE" != "lan" ]; then
  echo "Invalid --network-profile '$NETWORK_PROFILE': must be 'wan' or 'lan'." >&2
  exit 2
fi

ARCH="$(uname -m)"
MACOS_MAJOR="$(sw_vers -productVersion 2>/dev/null | cut -d. -f1 || true)"
MACOS_MAJOR="${MACOS_MAJOR:-15}"
HOST_LABEL="${HOST_LABEL:-$(scutil --get LocalHostName 2>/dev/null || hostname -s)}"
echo "=== mac-remote-mesh setup: ${HOST_LABEL} (arch=${ARCH}, macOS=${MACOS_MAJOR}, headless=${HEADLESS_HIDPI}, client_only=${CLIENT_ONLY}, profile=${NETWORK_PROFILE}) ==="

wait_launchd_unloaded() {
  local domain_target="$1"
  local proc_name="${2:-}"
  for _ in $(seq 1 25); do
    local proc_alive=0
    local svc_loaded=0
    if [ -n "$proc_name" ] && pgrep -x "$proc_name" >/dev/null 2>&1; then
      proc_alive=1
    fi
    if launchctl print "$domain_target" >/dev/null 2>&1; then
      svc_loaded=1
    fi
    if [ "$proc_alive" -eq 0 ] && [ "$svc_loaded" -eq 0 ]; then
      return 0
    fi
    sleep 0.2
  done
  return 0
}

# 0. Bootstrap prerequisites: Xcode Command Line Tools + Homebrew + Python 3
detect_brew_bin() {
  if [ -n "$BREW_BIN" ] && [ -x "$BREW_BIN" ]; then
    echo "$BREW_BIN"
  elif command -v brew >/dev/null 2>&1; then
    command -v brew
  elif [ "${MESH_DISABLE_SYSTEM_BREW:-0}" -ne 1 ] && [ -x /opt/homebrew/bin/brew ]; then
    echo "/opt/homebrew/bin/brew"
  elif [ "${MESH_DISABLE_SYSTEM_BREW:-0}" -ne 1 ] && [ -x /usr/local/bin/brew ]; then
    echo "/usr/local/bin/brew"
  else
    return 1
  fi
}

ensure_xcode_clt() {
  if command -v xcode-select >/dev/null 2>&1 && xcode-select -p >/dev/null 2>&1; then
    return 0
  fi
  echo "  -> Xcode Command Line Tools missing; attempting headless installation..."
  if command -v softwareupdate >/dev/null 2>&1; then
    local marker="/tmp/.com.apple.dt.CommandLineTools.installondemand.in-progress"
    touch "$marker" 2>/dev/null || true
    local clt_label
    clt_label="$(softwareupdate -l 2>/dev/null | awk -F'*' '/\*.*Command Line Tools/{sub(/^ Label: /,"",$2); print $2}' | sort -V | tail -n1 || true)"
    if [ -n "$clt_label" ]; then
      if [ "${EUID:-$(id -u)}" -eq 0 ] || [ -n "$SYSTEM_ROOT" ]; then
        softwareupdate -i "$clt_label" --verbose || true
      else
        sudo softwareupdate -i "$clt_label" --verbose || true
      fi
    fi
    rm -f "$marker" 2>/dev/null || true
  fi
  if command -v xcode-select >/dev/null 2>&1 && xcode-select -p >/dev/null 2>&1; then
    echo "  -> [OK] Xcode Command Line Tools installed."
    return 0
  fi
  if command -v xcode-select >/dev/null 2>&1; then
    xcode-select --install >/dev/null 2>&1 || true
  fi
  echo "ERROR: Xcode Command Line Tools are required before installing Homebrew." >&2
  echo "Complete the Apple Command Line Tools prompt (or rerun with sudo access) and re-run this script." >&2
  exit 1
}

ensure_homebrew() {
  BREW_BIN="$(detect_brew_bin || true)"
  if [ -z "$BREW_BIN" ]; then
    ensure_xcode_clt
    echo "  -> Homebrew not found; bootstrapping Homebrew (NONINTERACTIVE=1)..."
    if ! command -v curl >/dev/null 2>&1; then
      echo "ERROR: curl is required to install Homebrew." >&2
      exit 1
    fi
    local installer_script
    installer_script="$(curl -fsSL "$BREW_INSTALL_URL")"
    NONINTERACTIVE=1 /bin/bash -c "$installer_script"
    BREW_BIN="$(detect_brew_bin || true)"
    if [ -z "$BREW_BIN" ]; then
      echo "ERROR: Homebrew installation completed but brew binary was not found." >&2
      exit 1
    fi
  fi

  eval "$("$BREW_BIN" shellenv)"
  local zprofile="${HOME}/.zprofile"
  if [ ! -f "$zprofile" ] || ! grep -q "brew shellenv" "$zprofile" 2>/dev/null; then
    mkdir -p "$(dirname "$zprofile")"
    printf '\n# Added by mac-remote-mesh\neval "$(%s shellenv)"\n' "$BREW_BIN" >> "$zprofile"
  fi
}

ensure_cli_dependencies() {
  if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
    echo "  -> Python 3.9+ missing; installing python via Homebrew..."
    "$BREW_BIN" install python
    hash -r 2>/dev/null || true
  fi
  if [ "$NO_BREW_UPDATE" -eq 0 ]; then
    echo "  -> Refreshing Homebrew formulae & casks index..."
    "$BREW_BIN" update --quiet || echo "  -> [WARN] brew update failed; continuing with local index."
  fi
  export HOMEBREW_NO_AUTO_UPDATE=1
}

echo "[0/6] Ensuring Xcode CLT, Homebrew, and Python 3 prerequisites..."
ensure_homebrew
ensure_cli_dependencies
mkdir -p "$APPLICATIONS_DIR"

# 1. Clash Verge / Mihomo TUN exclusions + fake-ip-filter + MagicDNS + stale .ts.net hosts cleanup
CV_DIR="$HOME/Library/Application Support/io.github.clash-verge-rev.clash-verge-rev"
if [ -d "$CV_DIR" ]; then
  echo "[1/6] Configuring Clash Verge / Mihomo Tailscale exclusions (dual-side P2P safeguard)..."
  for fn in "config.yaml" "clash-verge.yaml" "profiles/Merge.yaml"; do
    target="${CV_DIR}/${fn}"
    if [ -f "$target" ]; then
      if [ "$fn" = "config.yaml" ]; then
        python3 "$PATCHER" clash "$target" --no-prepend-rules
      elif [ "$fn" = "clash-verge.yaml" ]; then
        python3 "$PATCHER" clash "$target" --rules-key rules
      else
        python3 "$PATCHER" clash "$target" --rules-key prepend-rules
      fi
    fi
  done

  SOCK_PATH="${MESH_MIHOMO_SOCK:-/var/run/clash-verge-service/users/$(id -u)/verge-mihomo.sock}"
  CV_YAML="${CV_DIR}/clash-verge.yaml"
  if [ -S "$SOCK_PATH" ] && [ -f "$CV_YAML" ]; then
    python3 - "$SOCK_PATH" "$CV_YAML" << 'PY'
import json, re, socket, sys
from pathlib import Path

sock_path, cv_path = sys.argv[1], Path(sys.argv[2])
text = cv_path.read_text(encoding="utf-8", errors="replace")
secret = ""
for ln in text.splitlines():
    if re.match(r"^secret:\s*", ln):
        secret = ln.split(":", 1)[1].strip().strip("'\"")
        break
body = json.dumps({"payload": text}).encode("utf-8")
hdrs = [
    "PUT /configs?force=true HTTP/1.1",
    "Host: localhost",
    "Content-Type: application/json",
    f"Content-Length: {len(body)}",
    "Connection: close",
]
if secret:
    hdrs.append(f"Authorization: Bearer {secret}")
req = ("\r\n".join(hdrs) + "\r\n\r\n").encode("utf-8") + body
try:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(5)
        s.connect(sock_path)
        s.sendall(req)
        resp = s.recv(1024).decode("utf-8", errors="replace").splitlines()[:1]
        print("  -> Mihomo hot-reload:", resp[0] if resp else "ok")
except OSError as exc:
    print(f"  -> Skipped Mihomo hot-reload ({exc})")
PY
  fi
else
  echo "[1/6] Clash Verge not detected; skipping Mihomo TUN patch (see configs/proxy-tailscale-bypass.conf for Surge/Shadowrocket)."
fi

# 2. Install or Upgrade via Homebrew Cask / Formula (with DMG fallback for legacy Intel macOS)
has_active_session_on_port() {
  local port_spec="$1"
  [ -n "$port_spec" ] || return 1
  command -v lsof >/dev/null 2>&1 || return 1
  lsof -nP -iTCP:"$port_spec" -sTCP:ESTABLISHED >/dev/null 2>&1
}

install_dmg_app() {
  local url="$1" expected_sha="$2" app_name="$3"
  local tmp_dmg
  tmp_dmg="$(mktemp "/tmp/${app_name// /-}.XXXXXX.dmg")"
  local mnt_dir
  echo "  -> Downloading ${app_name} DMG fallback..."
  curl -fL --retry 3 -o "$tmp_dmg" "$url"
  if [ -n "$expected_sha" ]; then
    echo "${expected_sha}  ${tmp_dmg}" | shasum -a 256 -c -
  fi
  mnt_dir="$(hdiutil attach -nobrowse -readonly "$tmp_dmg" | awk -F'\t' '/\/Volumes\//{print $NF; exit}')"
  rm -rf "${APPLICATIONS_DIR}/${app_name}"
  cp -R "${mnt_dir}/${app_name}" "${APPLICATIONS_DIR}/"
  hdiutil detach "$mnt_dir" -quiet || true
  rm -f "$tmp_dmg"
}

ensure_brew_cask() {
  local cask_name="$1"
  local app_bundle="$2"
  local live_port_spec="${3:-}"
  local app_path="${APPLICATIONS_DIR}/${app_bundle}"

  if [ "$cask_name" = "tailscale-app" ] && ! "$BREW_BIN" info --cask tailscale-app >/dev/null 2>&1; then
    if "$BREW_BIN" info --cask tailscale >/dev/null 2>&1; then
      cask_name="tailscale"
    fi
  fi

  if "$BREW_BIN" list --cask "$cask_name" >/dev/null 2>&1; then
    local is_outdated
    is_outdated="$("$BREW_BIN" outdated --cask --greedy-auto-updates --quiet "$cask_name" 2>/dev/null || true)"
    if [ -n "$is_outdated" ]; then
      if has_active_session_on_port "$live_port_spec" && [ "$FORCE_UPGRADE" -ne 1 ]; then
        echo "  -> [WARN] ${cask_name} has an available upgrade, but an active session is connected on :${live_port_spec}; skipping live restart (pass --force-upgrade to override)."
        return 0
      fi
      echo "  -> Upgrading outdated cask ${cask_name}..."
      "$BREW_BIN" upgrade --cask --greedy-auto-updates "$cask_name"
    else
      echo "  -> [OK] ${cask_name} (${app_bundle}) is already up to date."
    fi
    return 0
  fi

  if [ -d "$app_path" ]; then
    if [ -f "${app_path}/Contents/_MASReceipt/receipt" ]; then
      echo "  -> [OK] ${app_bundle} is managed by Mac App Store; keeping existing bundle."
      return 0
    fi
    if has_active_session_on_port "$live_port_spec" && [ "$FORCE_UPGRADE" -ne 1 ]; then
      echo "  -> [WARN] Pre-existing ${app_bundle} has an active session on :${live_port_spec}; skipping replacement (pass --force-upgrade to override)."
      return 0
    fi
    echo "  -> Adopting or upgrading existing ${app_bundle} under Homebrew cask ${cask_name}..."
    if ! "$BREW_BIN" install --cask --appdir="$APPLICATIONS_DIR" --adopt "$cask_name" 2>/dev/null; then
      "$BREW_BIN" install --cask --appdir="$APPLICATIONS_DIR" --force "$cask_name"
    fi
    return 0
  fi

  echo "  -> Installing cask ${cask_name}..."
  "$BREW_BIN" install --cask --appdir="$APPLICATIONS_DIR" "$cask_name"
}

ensure_sunshine_formula() {
  "$BREW_BIN" tap lizardbyte/homebrew
  "$BREW_BIN" trust --tap lizardbyte/homebrew >/dev/null 2>&1 || "$BREW_BIN" trust lizardbyte/homebrew >/dev/null 2>&1 || true

  local installed=0
  if "$BREW_BIN" list --formula sunshine >/dev/null 2>&1 || "$BREW_BIN" list --formula lizardbyte/homebrew/sunshine >/dev/null 2>&1; then
    installed=1
  fi

  if [ "$installed" -eq 1 ]; then
    local outdated
    outdated="$("$BREW_BIN" outdated --formula --quiet sunshine 2>/dev/null || "$BREW_BIN" outdated --formula --quiet lizardbyte/homebrew/sunshine 2>/dev/null || true)"
    if [ -n "$outdated" ]; then
      if has_active_session_on_port "47984-48010" && [ "$FORCE_UPGRADE" -ne 1 ]; then
        echo "  -> [WARN] sunshine has an available upgrade, but an active stream is connected on :47984-48010; skipping live restart (pass --force-upgrade to override)."
        return 0
      fi
      echo "  -> Stopping Sunshine and upgrading formula lizardbyte/homebrew/sunshine..."
      launchctl bootout "gui/$(id -u)/ai.home.sunshine" 2>/dev/null || true
      wait_launchd_unloaded "gui/$(id -u)/ai.home.sunshine" sunshine
      HOMEBREW_NO_INSTALL_CLEANUP=1 "$BREW_BIN" upgrade lizardbyte/homebrew/sunshine
    else
      echo "  -> [OK] sunshine is already installed and up to date."
    fi
  else
    echo "  -> Installing Sunshine formula from lizardbyte/homebrew..."
    HOMEBREW_NO_INSTALL_CLEANUP=1 "$BREW_BIN" install lizardbyte/homebrew/sunshine
  fi
}

echo "[2/6] Installing / upgrading remote mesh packages for ${ARCH} via Homebrew..."
ensure_brew_cask tailscale-app Tailscale.app || true

if [ "$ARCH" = "arm64" ]; then
  ensure_brew_cask rustdesk RustDesk.app "21118"
  ensure_brew_cask moonlight Moonlight.app
  if [ "$CLIENT_ONLY" -eq 0 ]; then
    ensure_sunshine_formula
  else
    echo "  --client-only set: skipping Sunshine server formula."
  fi
else
  echo "  Intel x86_64 detected: skipping Sunshine source build; using Homebrew cask for RustDesk + Moonlight."
  if [ "$MACOS_MAJOR" -ge 13 ]; then
    ensure_brew_cask rustdesk RustDesk.app "21118" || install_dmg_app \
      "https://github.com/rustdesk/rustdesk/releases/download/1.5.3/rustdesk-1.5.3-x86_64.dmg" \
      "74d06e6b2e273a128e8d36313e30d47db2063f453a4235ed4d9e5cdfdf9be538" \
      "RustDesk.app"
    ensure_brew_cask moonlight Moonlight.app || install_dmg_app \
      "https://github.com/moonlight-stream/moonlight-qt/releases/download/v6.2.0/Moonlight-6.2.0.dmg" \
      "" \
      "Moonlight.app"
  else
    [ -d "${APPLICATIONS_DIR}/RustDesk.app" ] || install_dmg_app \
      "https://github.com/rustdesk/rustdesk/releases/download/1.5.3/rustdesk-1.5.3-x86_64.dmg" \
      "74d06e6b2e273a128e8d36313e30d47db2063f453a4235ed4d9e5cdfdf9be538" \
      "RustDesk.app"
  fi
fi

# 3. Optional Headless 2x HiDPI Virtual Screen (BetterDisplay)
if [ "$HEADLESS_HIDPI" -eq 1 ]; then
  echo "[3/6] Installing/upgrading BetterDisplay (${HIDPI_RES} @ 2x HiDPI, 60Hz SDR) BEFORE retiring legacy remote daemons..."
  ensure_brew_cask betterdisplay BetterDisplay.app
  LOGIN_ITEMS="$(osascript -e 'tell application "System Events" to get name of every login item' 2>/dev/null || true)"
  if ! echo "$LOGIN_ITEMS" | grep -q "BetterDisplay"; then
    osascript -e "tell application \"System Events\" to make login item at end with properties {path:\"${APPLICATIONS_DIR}/BetterDisplay.app\", hidden:true}" >/dev/null 2>&1 || true
  fi
  open -g -a "${APPLICATIONS_DIR}/BetterDisplay.app" 2>/dev/null || true
  BREW_PREFIX="$("$BREW_BIN" --prefix 2>/dev/null || true)"
  BD_CLI="${BREW_PREFIX:+${BREW_PREFIX}/bin/betterdisplaycli}"
  [ -n "$BD_CLI" ] && [ -x "$BD_CLI" ] || BD_CLI="$(command -v betterdisplaycli 2>/dev/null || true)"
  [ -n "$BD_CLI" ] && [ -x "$BD_CLI" ] || BD_CLI="/opt/homebrew/bin/betterdisplaycli"
  [ -x "$BD_CLI" ] || BD_CLI="/usr/local/bin/betterdisplaycli"
  [ -x "$BD_CLI" ] || BD_CLI="${APPLICATIONS_DIR}/BetterDisplay.app/Contents/MacOS/BetterDisplay"
  for _ in $(seq 1 25); do
    if "$BD_CLI" get -identifiers >/dev/null 2>&1; then
      break
    fi
    sleep 0.2
  done
  VS_NAME="${HOST_LABEL}-HiDPI"
  if ! "$BD_CLI" get -identifiers 2>/dev/null | grep -q "$VS_NAME"; then
    "$BD_CLI" create -type=VirtualScreen -virtualScreenName="$VS_NAME" -aspectWidth=16 -aspectHeight=10 -virtualScreenHiDPI=on >/dev/null || true
  fi
  "$BD_CLI" set -nameLike="$VS_NAME" -connected=on >/dev/null || true
  sleep 0.5
  "$BD_CLI" set -nameLike="$VS_NAME" -resolution="$HIDPI_RES" -hiDPI=on -refreshRate=60Hz -main=on >/dev/null || true
  system_profiler SPDisplaysDataType 2>/dev/null | grep -A 6 "$VS_NAME" || true
else
  echo "[3/6] Skipping headless virtual display (--headless-hidpi not set)."
fi

# 4. Configure RustDesk (:21118 direct + H.264), Moonlight client defaults, SMB & SSH
echo "[4/6] Configuring RustDesk, Moonlight client presets, SMB sharing speedups, and SSH keepalive..."
defaults write com.apple.desktopservices DSDontWriteNetworkStores -bool true 2>/dev/null || true
defaults write com.apple.desktopservices DSDontWriteUSBStores -bool true 2>/dev/null || true

if [ -f "$HOME/.ssh/config" ] || [ -d "$HOME/.ssh" ]; then
  python3 "$PATCHER" ssh "$HOME/.ssh/config"
  chmod 600 "$HOME/.ssh/config" 2>/dev/null || true
fi

if [ -d "${APPLICATIONS_DIR}/Moonlight.app" ]; then
  if [ "$NETWORK_PROFILE" = "lan" ]; then
    ML_BITRATE=35000
  else
    ML_BITRATE=10000
  fi
  defaults write com.moonlight-stream.Moonlight width -int 2560 2>/dev/null || true
  defaults write com.moonlight-stream.Moonlight height -int 1600 2>/dev/null || true
  defaults write com.moonlight-stream.Moonlight fps -int 60 2>/dev/null || true
  defaults write com.moonlight-stream.Moonlight bitrate -int "$ML_BITRATE" 2>/dev/null || true
  defaults write com.moonlight-stream.Moonlight absolutemousemode -bool true 2>/dev/null || true
  defaults write com.moonlight-stream.Moonlight videocfg -int 2 2>/dev/null || true
  defaults write com.moonlight-stream.Moonlight capturesyskeys -int 2 2>/dev/null || true
  defaults write com.moonlight-stream.Moonlight framepacing -bool true 2>/dev/null || true
  defaults write com.moonlight-stream.Moonlight enablevsync -bool true 2>/dev/null || true
fi

RD_TOML="$HOME/Library/Preferences/com.carriez.RustDesk/RustDesk2.toml"
if [ ! -f "$RD_TOML" ] && [ -d "${APPLICATIONS_DIR}/RustDesk.app" ]; then
  open -g -a "${APPLICATIONS_DIR}/RustDesk.app" 2>/dev/null || true
  sleep 2
  killall RustDesk 2>/dev/null || true
  sleep 0.5
fi
python3 "$PATCHER" rustdesk "$RD_TOML"

# 5. LaunchAgents: caffeinate keepawake (headless/server only), RustDesk (unless system daemon exists), and Sunshine (arm64)
echo "[5/6] Configuring LaunchAgents and Sunshine MTU/CSRF hardening..."
mkdir -p "$HOME/Library/Logs" "$HOME/Library/LaunchAgents"

SERVICES=()

if [ "$HEADLESS_HIDPI" -eq 1 ] || [ "$PREVENT_SLEEP" -eq 1 ]; then
  cat > "$HOME/Library/LaunchAgents/ai.home.display-keepawake.plist" << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>ai.home.display-keepawake</string>
    <key>ProgramArguments</key><array><string>/usr/bin/caffeinate</string><string>-d</string><string>-i</string></array>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
</dict>
</plist>
EOF
  SERVICES+=(ai.home.display-keepawake)
else
  echo "  -> Laptop / non-headless mode: skipping caffeinate keepawake LaunchAgent to preserve battery sleep."
  if [ -f "$HOME/Library/LaunchAgents/ai.home.display-keepawake.plist" ]; then
    launchctl bootout "gui/$(id -u)/ai.home.display-keepawake" 2>/dev/null || true
    wait_launchd_unloaded "gui/$(id -u)/ai.home.display-keepawake"
    rm -f "$HOME/Library/LaunchAgents/ai.home.display-keepawake.plist"
  fi
fi

if [ -f "${SYSTEM_ROOT}/Library/LaunchDaemons/com.carriez.RustDesk_service.plist" ]; then
  echo "  -> Official system RustDesk LaunchDaemon present; skipping user LaunchAgent to avoid port conflict."
  if [ -f "$HOME/Library/LaunchAgents/ai.home.rustdesk.plist" ]; then
    launchctl bootout "gui/$(id -u)/ai.home.rustdesk" 2>/dev/null || true
    wait_launchd_unloaded "gui/$(id -u)/ai.home.rustdesk"
    rm -f "$HOME/Library/LaunchAgents/ai.home.rustdesk.plist"
  fi
else
  cat > "$HOME/Library/LaunchAgents/ai.home.rustdesk.plist" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>ai.home.rustdesk</string>
    <key>ProgramArguments</key><array><string>${APPLICATIONS_DIR}/RustDesk.app/Contents/MacOS/RustDesk</string></array>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>StandardOutPath</key><string>${HOME}/Library/Logs/rustdesk-agent.log</string>
    <key>StandardErrorPath</key><string>${HOME}/Library/Logs/rustdesk-agent.err.log</string>
</dict>
</plist>
EOF
  SERVICES+=(ai.home.rustdesk)
fi

TS_MISSING_IP=0
if [ "$ARCH" = "arm64" ] && [ "$CLIENT_ONLY" -eq 0 ]; then
  SUN_BIN="$("$BREW_BIN" --prefix)/opt/sunshine/bin/sunshine"
  [ -x "$SUN_BIN" ] || SUN_BIN="$(command -v sunshine 2>/dev/null || true)"
  if [ -n "$SUN_BIN" ] && [ -x "$SUN_BIN" ]; then
    mkdir -p "$HOME/.config/sunshine" "$HOME/Library/Logs/sunshine"
    # Stop Sunshine before writing config so exiting process does not overwrite changes
    launchctl bootout "gui/$(id -u)/ai.home.sunshine" 2>/dev/null || true
    wait_launchd_unloaded "gui/$(id -u)/ai.home.sunshine" sunshine

    TS_IP="$("${APPLICATIONS_DIR}/Tailscale.app/Contents/MacOS/Tailscale" ip -4 2>/dev/null | head -n1 || tailscale ip -4 2>/dev/null | head -n1 || true)"
    DEFAULT_IFACE="$(route -n get default 2>/dev/null | awk '/interface:/{print $2; exit}' || true)"
    LAN_IP=""
    for iface in "$DEFAULT_IFACE" en0 en1; do
      [ -n "$iface" ] || continue
      LAN_IP="$(ipconfig getifaddr "$iface" 2>/dev/null || true)"
      [ -n "$LAN_IP" ] && break
    done
    if [ -z "$TS_IP" ]; then
      TS_MISSING_IP=1
    fi
    CSRF_ORIGINS=""
    for ip in "$TS_IP" "$LAN_IP"; do
      [ -n "$ip" ] && CSRF_ORIGINS="${CSRF_ORIGINS:+${CSRF_ORIGINS},}https://${ip}:47990"
    done

    SUN_CONF="$HOME/.config/sunshine/sunshine.conf"
    python3 "$PATCHER" sunshine "$SUN_CONF" --host-label "$HOST_LABEL" --csrf-origins "$CSRF_ORIGINS"

    # Auto-initialize Web UI admin credentials: confirm --creds succeeds BEFORE saving in Keychain
    SUN_STATE="$HOME/.config/sunshine/sunshine_state.json"
    if [ ! -f "$SUN_STATE" ] || ! grep -q '"password"' "$SUN_STATE" 2>/dev/null; then
      RAND_PW="$(python3 -c 'import secrets; print(secrets.token_urlsafe(18))')"
      if "$SUN_BIN" --creds admin "$RAND_PW" "$SUN_CONF" >/dev/null 2>&1; then
        if command -v security >/dev/null 2>&1; then
          security add-generic-password -U -a admin -s "mac-remote-mesh-sunshine" -w "$RAND_PW" >/dev/null 2>&1 || true
        fi
        echo "  -> Initialized Sunshine Web UI account ('admin') and saved password to macOS Keychain (mac-remote-mesh-sunshine)."
      else
        echo "  -> [WARN] Failed to initialize Sunshine Web UI credentials via --creds; Keychain not updated."
      fi
    fi

    cat > "$HOME/Library/LaunchAgents/ai.home.sunshine.plist" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>ai.home.sunshine</string>
    <key>ProgramArguments</key>
    <array>
        <string>${SUN_BIN}</string>
        <string>${HOME}/.config/sunshine/sunshine.conf</string>
    </array>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>StandardOutPath</key><string>${HOME}/Library/Logs/sunshine/sunshine.log</string>
    <key>StandardErrorPath</key><string>${HOME}/Library/Logs/sunshine/sunshine.err.log</string>
</dict>
</plist>
EOF
    SERVICES+=(ai.home.sunshine)
  fi
fi

for svc in "${SERVICES[@]}"; do
  launchctl bootout "gui/$(id -u)/${svc}" 2>/dev/null || true
  wait_launchd_unloaded "gui/$(id -u)/${svc}"
  if ! launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/${svc}.plist" 2>/dev/null; then
    echo "  -> [WARN] launchctl bootstrap gui/$(id -u) failed for ${svc} (sign in to the macOS GUI desktop session at least once)."
  fi
done

if [ "$PREVENT_SLEEP" -eq 1 ]; then
  echo "Applying always-on headless server power settings (requires sudo)..."
  sudo pmset -a sleep 0 displaysleep 0 autorestart 1 womp 1
fi

TS_CLI="${APPLICATIONS_DIR}/Tailscale.app/Contents/MacOS/Tailscale"
[ -x "$TS_CLI" ] || TS_CLI="$(command -v tailscale || true)"
if [ -n "$TS_CLI" ]; then
  if "$TS_CLI" debug netmap 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(2)
pf = d.get("PacketFilter")
pfr = d.get("PacketFilterRules")
if isinstance(pf, list) and len(pf) == 0 and not pfr:
    sys.exit(10)
' ; then
    :
  else
    rc=$?
    if [ "$rc" -eq 10 ]; then
      echo "⚠️  [WARN] Tailscale ACL PacketFilter for this host is empty (inbound WireGuard traffic dropped by default);" >&2
      echo "    peers connecting to :21118 may hit 'error: reset by peer'. Allow autogroup:member in https://console.tailscale.com/admin/acls/file." >&2
    fi
  fi
fi

echo "[6/6] Opening macOS Privacy Settings for one-time Screen Recording & Accessibility approval..."
if [ "$SKIP_PRIVACY_OPEN" -ne 1 ]; then
  open "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture" >/dev/null 2>&1 || true
fi
if [ "$TS_MISSING_IP" -eq 1 ]; then
  echo "⚠️  [ACTION REQUIRED] Tailscale is not signed in yet, so csrf_allowed_origins lacks your Tailscale IP."
  echo "    Open Tailscale.app to sign in, then re-run this script (idempotent) to add https://<tailscale-ip>:47990."
fi
echo "✅ Setup complete! Run 'bash scripts/doctor-remote-mesh.sh' to verify health,"
echo "   approve Screen Recording & Accessibility for RustDesk / Sunshine / BetterDisplay,"
echo "   in RustDesk Settings enable Service (Root Daemon for lockscreen unlock) & set a permanent password,"
echo "   and pair Moonlight via 'bash scripts/pair-sunshine-pin.sh <PIN> <ClientName>'."
