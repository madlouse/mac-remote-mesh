# AGENTS.md — AI Agent Execution Contract for `mac-remote-mesh`

You are configuring a macOS remote desktop & multi-device sharing mesh (`Tailscale + RustDesk + Sunshine/Moonlight + BetterDisplay`) to replace commercial tools such as **UU Remote (UU 远程)** with **zero recurring subscription fees, ~275 MiB lower core footprint (73% reduction vs UURemote's ~375 MiB), and sharper `2x HiDPI` Retina text**.

Follow this exact **5-Phase Execution SOP** and **Mandatory Safety Rules**. Prefer running the repository's idempotent scripts rather than asking the user to click through GUI menus manually.

---

## Mandatory Safety & Pitfall Rules (NEVER VIOLATE)

1. **Zero-Display Blackout Rule (Headless Macs)**:
   - On a Mac mini / Mac Studio without a physical monitor or HDMI dummy plug, a legacy remote app (such as `UURemoteServer`) often hosts the **sole** online virtual display.
   - **NEVER** stop, kill, or uninstall `UURemote` until you have installed `BetterDisplay`, connected the `2x HiDPI` virtual screen (`--headless-hidpi`), and verified at least **two** `Online: Yes` displays (or at least one physical/BetterDisplay display with zero `UURemoteServer`) via `system_profiler SPDisplaysDataType`.
   - `scripts/remove-uuremote.sh` enforces `DISPLAY_COUNT >= 2` whenever `UURemoteServer` is present in `ioreg` (unless `--force` is passed).
2. **Never Auto-Kill Live Remote Sessions While Connected**:
   - Check `lsof -nP -iTCP:5900 -iTCP:21115-21119 -iTCP:47984-48010` first. `setup-mac-remote-mesh.sh` automatically skips upgrading `rustdesk` (`:21118`) and `sunshine` (`:47984-48010`) when an `ESTABLISHED` session is active unless `--force-upgrade` is passed.
3. **GUI CLI Traps on macOS (`--help` hangs)**:
   - **NEVER** run `RustDesk --help` or `BetterDisplay --help` inside automated commands — both launch the GUI event loop and block indefinitely. Always invoke `betterdisplaycli help` (no leading dashes) or fallback `/Applications/BetterDisplay.app/Contents/MacOS/BetterDisplay help`, and edit `RustDesk2.toml` `[options]` via `scripts/patch_mesh_configs.py`.
4. **Self-Saving Daemon Rule (`Sunshine`)**:
   - `Sunshine` overwrites `$HOME/.config/sunshine/sunshine.conf` from memory on `SIGTERM` / reload. Always `launchctl bootout` and wait until `pgrep -x sunshine` and `launchctl print gui/$(id -u)/<label>` clear completely before editing `sunshine.conf`, then `launchctl bootstrap` again.
5. **Pre-Flight `sudo` Verification**:
   - Before invoking `softwareupdate -i`, `--prevent-sleep`, or `remove-uuremote.sh` in non-interactive shells, check `sudo -n true 2>/dev/null`. If `sudo` requires a password prompt you cannot supply cleanly, pause and ask the user to run that `sudo` command in their terminal.
6. **No `self-hosted` CI Runners on Public Repositories & Zero Personal/Proxy-Node Leaks**:
   - Never attach a `self-hosted` GitHub Actions runner to this public repository or fork, and never commit `/Users/<name>/`, real Tailnet IDs, real node IPs, or credentials.
   - **Proxy Node Privacy Rule**: Never read, print, upload, or modify the user's proxy server nodes, subscriptions, or `proxy-groups` / `proxy-providers` URLs (`proxies` sections). Only inject generic RFC 6598 Tailscale `DIRECT` bypass rules (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`, `+.ts.net -> 100.100.100.100`, ports `41641`, `3478`, `21115-21119`) declaratively via `patch_mesh_configs.py` (preferring Clash Verge global `Merge.yaml` / `tun` + `dns` + `rules`) or guide the user's Shadowrocket / Surge rules.

---

## Five-Phase Agent Execution SOP

### Phase 1 — Read-Only Host Triage (Always Run First)
```bash
bash scripts/doctor-remote-mesh.sh
sysctl -n hw.model
system_profiler SPDisplaysDataType
ioreg -lw0 | grep -E "UURemoteServer|BetterDisplay" || true
uname -m
```
Determine:
- **Architecture**: `arm64` (Apple Silicon -> RustDesk + Sunshine [unless `--client-only`] + Moonlight) vs `x86_64` (Intel -> skip Sunshine source build; deploy RustDesk `x86_64` + Moonlight Universal client).
- **Display Role (Be Explicit!)**:
  - `Macmini*` / `MacStudio*` with **0 online displays** OR **only `UURemoteServer`** -> **Headless host (`--headless-hidpi`)**.
  - If a real physical monitor (Dell/LG/Studio Display/HDMI monitor) is attached alongside `Macmini`, confirm with the user before enabling `--headless-hidpi`.
  - `MacBook*` / `iMac*` -> **Physical/built-in display (do NOT pass `--headless-hidpi`; `setup` automatically skips `caffeinate` to protect laptop battery sleep)**.
- **Client-Only vs Mutual Control**: Ask whether an `arm64` laptop should skip running Sunshine server (`--client-only`).
- **Proxy Client**: check `$HOME/Library/Application Support/io.github.clash-verge-rev.clash-verge-rev` or Surge.

### Phase 2 — Confirm Ambiguous Choices With User (1 Brief Question Only)
If clear from hardware triage, proceed; only ask what cannot be inferred:
1. For headless hosts: keep default `1440x900` (`2880x1800 @ 2x HiDPI`) or custom `--hidpi-res <WxH>`? Also enable `--prevent-sleep` (`pmset sleep 0 displaysleep 0`)?
2. For Moonlight defaults: cross-ISP WAN (`--network-profile wan`: `10 Mbps`) or home LAN (`--network-profile lan`: `35 Mbps`)?
3. For `arm64` MacBook clients: pass `--client-only` if they do not need remote Sunshine audio streaming *into* their laptop?

### Phase 3 — Run One-Command Automated Setup
For headless Apple Silicon hosts (e.g., Mac mini):
```bash
bash scripts/setup-mac-remote-mesh.sh --headless-hidpi --network-profile wan
```
*(Add `--prevent-sleep` if 24/7 wake-on-LAN / zero-sleep is desired and `sudo` is available.)*

For client laptops (`arm64` MacBook Pro without needing Sunshine server):
```bash
bash scripts/setup-mac-remote-mesh.sh --client-only --network-profile wan
```
For Intel `x86_64` iMac / MacBook or `arm64` desktops that should also serve Sunshine:
```bash
bash scripts/setup-mac-remote-mesh.sh --network-profile wan
```

What `setup-mac-remote-mesh.sh` automates:
- `[0/6]` Bootstraps Xcode CLT (`softwareupdate`), Homebrew (`NONINTERACTIVE=1`, adds `brew shellenv` to `~/.zprofile`), Python 3.9+, and runs `brew update --quiet` (skip with `--no-brew-update`).
- `[1/6]` Patches Clash Verge / Mihomo `config.yaml`, `clash-verge.yaml` (`rules:` prepend), and `profiles/Merge.yaml` (`prepend-rules:`): adds `100.64.0.0/10` + `fd7a:115c:a1e0::/48` TUN exclusions (converting inline `[]`), quotes `find-process-mode: 'off'`, adds `fake-ip-filter` + `+.ts.net -> 100.100.100.100`, strips stale `.ts.net` under `hosts:`, and hot-reloads Mihomo via Unix socket (`{"payload": ...}`).
- `[2/6]–[3/6]` Installs & upgrades via `brew install --cask` / formula (`tailscale-app`, `rustdesk`, `moonlight`, `--headless-hidpi` `betterdisplay`, `lizardbyte/homebrew/sunshine` via `brew tap` + `brew trust --tap`). Adopts/forces non-MAS manual `.app` bundles, preserves `_MASReceipt` App Store apps, and protects live `:21118` / `:47984-48010` sessions unless `--force-upgrade` is passed.
- `[4/6]–[6/6]` Writes `[options]` inside `RustDesk2.toml`, configures Moonlight (`absolutemousemode=true`, `fps=60`, `videocfg=2`, `bitrate=10000|35000`), hardens `sunshine.conf` (`packetsize=1024`, `fec_percentage=20`, dynamic `csrf_allowed_origins` including default-route NIC + Tailscale IP) and initializes `admin` creds before storing in Keychain, installs LaunchAgents (only installing `ai.home.display-keepawake` when `--headless-hidpi` or `--prevent-sleep` is set), and sets SMB `DSDontWriteNetworkStores`.

### Phase 4 — Interactive Pause Points & Zero-Browser Pairing
Ask the user to complete these GUI steps before final verification:
1. **Tailscale Login & ACL Gate**:
   - If `doctor` or `setup` warns `Tailscale is not signed in yet` (empty `TS_IP`), run `open -a Tailscale`, wait for the user to sign in, then **re-run the exact same `setup-mac-remote-mesh.sh --no-brew-update ...` command** so `sunshine.conf` captures `https://<tailscale-ip>:47990` in `csrf_allowed_origins`!
   - If `doctor` or `setup` warns `Tailscale ACL PacketFilter is empty` (common when servers use `tag:...` while personal laptops remain untagged member devices), **never** add `tag:...` or `Subnets` to personal laptops (which breaks Taildrop); ask the user to allow `autogroup:member` in `https://console.tailscale.com/admin/acls/file`.
2. **macOS SIP Privacy Permissions**: Approve **Screen Recording** and **Accessibility** for `RustDesk`, `Sunshine` (`arm64`), and `BetterDisplay` (if headless).
3. **RustDesk Service & Password**: Inside `RustDesk -> Settings`, set a **permanent password**, and (if lockscreen password unlock is needed on a host) click **Enable Service** to install `/Library/LaunchDaemons/com.carriez.RustDesk_service.plist`. Always instruct clients to dial `<tailscale-ip>:21118` explicitly (ignoring any `198.18.x.x` Fake-IP in `RustDesk2.toml`).
4. **Moonlight PIN Pairing** (after user clicks host in Moonlight):
   ```bash
   bash scripts/pair-sunshine-pin.sh <4-digit-PIN> "<Client-Name>"
   ```
5. **Client-Side Proxy Bypass**: Remind the user to run `setup-mac-remote-mesh.sh` on client Macs, or paste Surge/Shadowrocket rules from `configs/proxy-tailscale-bypass.conf` on iPhone/iPad (noting iOS allows only 1 active system VPN profile unless bridged via Surge/bypass). If a user runs custom dynamic Clash profile scripts (`Script.js`) that rewrite `fake-ip-filter` / `rules`, remind them to keep `ts.net`, `tailscale.io`, `tailscale.com`, and `rustdesk.com` exempted and `+.ts.net -> 100.100.100.100` intact.

### Phase 5 — Final Check & Safe Uninstallation
```bash
bash scripts/doctor-remote-mesh.sh
system_profiler SPDisplaysDataType
```
Confirm `doctor` reports `[OK]` on `:21118` listening, `HiDPI Retina canvas` (if headless), `csrf_allowed_origins` matching `TS_IP`, and the user has verified live mouse/keyboard input. Only then retire UU Remote:
```bash
sudo bash scripts/remove-uuremote.sh
```
