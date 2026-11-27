---
name: mac-remote-mesh
description: >-
  Replace commercial macOS remote desktop tools (e.g. UU Remote) with a zero-subscription,
  Retina-sharp symmetric mesh using Tailscale + RustDesk (:21118) + Sunshine/Moonlight (arm64)
  + BetterDisplay (2x HiDPI virtual display). Handles bare-Mac Homebrew bootstrap, brew cask upgrades,
  Clash/Mihomo TUN bypass, Tailscale 1280-MTU fixes, Keychain PIN pairing, and blackout-safe cleanup.
---

# mac-remote-mesh Agent Skill

Locate the repository root:
- If `../../AGENTS.md` exists relative to this `SKILL.md` file, read it directly.
- Otherwise (when installed standalone under `~/.agents/skills/`), locate the user's clone or run `git clone https://github.com/madlouse/mac-remote-mesh.git` and read its `AGENTS.md`.

## Quick Execution Workflow

1. **Read-Only Triage**:
   ```bash
   bash <repo>/scripts/doctor-remote-mesh.sh
   sysctl -n hw.model
   system_profiler SPDisplaysDataType
   ```
2. **Automated Idempotent Setup** (bootstraps CLT/Homebrew if absent; upgrades outdated casks/formulae safely):
   - Headless Mac mini / Mac Studio:
     ```bash
     bash <repo>/scripts/setup-mac-remote-mesh.sh --headless-hidpi --network-profile wan
     ```
   - Laptop client (`arm64` MacBook without needing Sunshine server):
     ```bash
     bash <repo>/scripts/setup-mac-remote-mesh.sh --client-only --network-profile wan
     ```
   - Physical-display Mac host / Intel `x86_64` Mac:
     ```bash
     bash <repo>/scripts/setup-mac-remote-mesh.sh --network-profile wan
     ```
   *(Optional flags: `--hidpi-res 1440x900`, `--prevent-sleep`, `--no-brew-update`, `--force-upgrade`, `--check`.)*
3. **Interactive Gate (Tailscale Login + Permissions + PIN)**:
   - If Tailscale was freshly installed and `TS_IP` was empty during run 1, have the user sign in to Tailscale and re-run `setup-mac-remote-mesh.sh --no-brew-update ...` to update Sunshine `csrf_allowed_origins`.
   - Ask user to grant Screen Recording + Accessibility permissions and enable RustDesk's system service + permanent password.
   - For Moonlight pairing, keep the 4-digit PIN prompt open and run:
     ```bash
     bash <repo>/scripts/pair-sunshine-pin.sh <4-digit-PIN> "<Client-Name>"
     ```
4. **Verify & Safely Retire UU Remote**:
   ```bash
   bash <repo>/scripts/doctor-remote-mesh.sh
   sudo bash <repo>/scripts/remove-uuremote.sh
   ```

## Critical Invariants
- Never run `BetterDisplay --help` or `RustDesk --help` in CLI automation (GUI blocks event loop). Use `betterdisplaycli help` (or `/Applications/BetterDisplay.app/Contents/MacOS/BetterDisplay help`).
- Never stop `UURemoteServer` until at least 2 displays are `Online: Yes` (enforced by `remove-uuremote.sh`).
- Always apply proxy TUN bypasses (`configs/proxy-tailscale-bypass.conf`) on **both** host and client devices.
- Always `launchctl bootout` Sunshine before editing `sunshine.conf`.
