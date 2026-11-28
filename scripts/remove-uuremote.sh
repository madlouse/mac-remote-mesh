#!/usr/bin/env bash
set -euo pipefail

# Safe UU Remote (UURemote) uninstaller with zero-display blackout guard.
# Usage: sudo bash scripts/remove-uuremote.sh [--force]

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  cat << 'USAGE'
Usage: sudo bash scripts/remove-uuremote.sh [--force]

Safely retires NetEase UURemote daemons, app bundle, and user caches while
protecting headless Macs from losing their sole online virtual display.

Options:
  --force   Bypass the sole virtual display safety check (use only when a physical
            monitor or hardware HDMI dummy plug is attached).
USAGE
  exit 0
fi

FORCE_REMOVE=0
if [ "${1:-}" = "--force" ]; then
  FORCE_REMOVE=1
fi

APPLICATIONS_DIR="${MESH_APPS_DIR:-/Applications}"
SYSTEM_ROOT="${MESH_ROOT_DIR:-}"
ASSUME_ROOT="${MESH_ASSUME_ROOT:-0}"

echo "=== UU Remote (UURemote) Safe Uninstaller ==="
echo "Confirm you can already control this Mac via RustDesk (<tailscale-ip>:21118) or Moonlight/SSH."

if [ -z "$SYSTEM_ROOT" ] || [ "$ASSUME_ROOT" -ne 1 ]; then
  if [ "${EUID:-$(id -u)}" -ne 0 ]; then
    echo "Requesting administrator privileges (sudo) to unload root daemons..."
    exec sudo "$0" "$@"
  fi
fi

if [ -n "$SYSTEM_ROOT" ]; then
  TARGET_HOME="$HOME"
  TARGET_UID="$(id -u)"
else
  TARGET_USER="${SUDO_USER:-$(stat -f '%Su' /dev/console)}"
  TARGET_UID="$(id -u "$TARGET_USER")"
  TARGET_HOME="$(python3 -c 'import pwd, sys; print(pwd.getpwnam(sys.argv[1]).pw_dir)' "$TARGET_USER")"
fi

# Zero-display blackout guard: UURemoteServer often creates the sole virtual screen on headless Macs.
# Only permit uninstall if at least 2 displays are Online (i.e. UU + another physical or virtual display).
if [ "$FORCE_REMOVE" -ne 1 ] && ioreg -lw0 2>/dev/null | grep -q "UURemoteServer"; then
  DISPLAY_COUNT="$(system_profiler SPDisplaysDataType 2>/dev/null | grep -c "Online: Yes" || true)"
  if [ "${DISPLAY_COUNT:-0}" -lt 2 ]; then
    echo "ERROR: UURemoteServer is still active and only ${DISPLAY_COUNT:-0} online display(s) exist (need >= 2 displays online before retiring UURemote)." >&2
    echo "Removing UURemote right now on a headless Mac can cause a 0-display blackout." >&2
    echo "Run 'bash scripts/setup-mac-remote-mesh.sh --headless-hidpi' first and verify SPDisplaysDataType shows >= 2 Online: Yes (including BetterDisplay)," >&2
    echo "or pass --force if a physical display / HDMI dummy plug is connected." >&2
    exit 1
  fi
fi

echo "[1/4] Stopping UURemote LaunchAgent and root LaunchDaemon..."
launchctl bootout "gui/${TARGET_UID}/com.netease.uuremote.agent" 2>/dev/null || true
launchctl bootout system/com.netease.uuremote.daemon 2>/dev/null || true
launchctl disable "gui/${TARGET_UID}/com.netease.uuremote.agent" 2>/dev/null || true
launchctl disable system/com.netease.uuremote.daemon 2>/dev/null || true

killall -9 UURemote UURemoteServer UURemoteDaemon UURemoteService UURemoteUpdater 2>/dev/null || true

echo "[2/4] Removing system plists and ${APPLICATIONS_DIR}/UURemote.app..."
rm -f "${SYSTEM_ROOT}/Library/LaunchDaemons/com.netease.uuremote.daemon.plist"
rm -f "${SYSTEM_ROOT}/Library/LaunchAgents/com.netease.uuremote.agent.plist"
rm -rf "${APPLICATIONS_DIR}/UURemote.app"

echo "[3/4] Cleaning user-level caches and preferences..."
rm -rf \
  "${TARGET_HOME}/Library/Application Support/UURemote" \
  "${TARGET_HOME}/Library/Application Support/com.netease.uuremote" \
  "${TARGET_HOME}/Library/Application Support/com.netease.uuremote.updater" \
  "${TARGET_HOME}/Library/Application Support/com.netease.uuremote.server" \
  "${TARGET_HOME}/Library/Application Support/com.netease.uuremote.helper" \
  "${TARGET_HOME}/Library/Caches/com.netease.uuremote" \
  "${TARGET_HOME}/Library/Caches/com.netease.uuremote.server" \
  "${TARGET_HOME}/Library/Caches/com.netease.uuremote.updater" \
  "${TARGET_HOME}/Library/HTTPStorages/com.netease.uuremote" \
  "${TARGET_HOME}/Library/Preferences/com.netease.uuremote.plist" \
  "${TARGET_HOME}/Library/Saved Application State/com.netease.uuremote.savedState" \
  "${TARGET_HOME}/Library/WebKit/com.netease.uuremote"

pkgutil --forget com.netease.uuremote 2>/dev/null || true

echo "[4/4] Verifying zero remaining UURemote processes..."
if pgrep -fi uuremote >/dev/null 2>&1; then
  echo "WARNING: Remaining processes detected:" >&2
  ps aux | grep -Ei uuremote | grep -v grep || true
  exit 1
fi

echo "✅ UURemote cleanly removed. Display keepawake is handled by BetterDisplay + caffeinate -d -i."
