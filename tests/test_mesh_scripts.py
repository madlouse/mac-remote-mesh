"""Comprehensive unit and sandboxed E2E integration tests for all mac-remote-mesh scripts."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from check_sanitization import scan_bytes, scan_git_history, scan_repo  # noqa: E402
from patch_mesh_configs import (  # noqa: E402
    patch_clash_yaml_text,
    patch_rustdesk_toml_text,
    patch_ssh_config_text,
    patch_sunshine_conf_text,
)


def _write_exec(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _build_mock_sandbox(root: Path, state: dict) -> tuple[dict[str, str], Path]:
    """Create a completely isolated fake macOS HOME/Apps/brew/tool sandbox."""
    home = root / "home"
    apps = root / "Applications"
    sys_root = root / "sysroot"
    brew_prefix = root / "homebrew"
    mock_bin = root / "mock_bin"
    log_file = root / "calls.log"
    state_file = root / "state.json"

    for d in (home, apps, sys_root / "Library" / "LaunchDaemons", brew_prefix / "bin", brew_prefix / "opt" / "sunshine" / "bin", mock_bin):
        d.mkdir(parents=True, exist_ok=True)

    state_file.write_text(json.dumps(state), encoding="utf-8")

    py_link = mock_bin / "python3"
    if not py_link.exists():
        py_link.symlink_to(sys.executable)

    _write_exec(
        mock_bin / "uname",
        f"#!/usr/bin/env bash\nif [ \"$1\" = \"-m\" ]; then echo \"{state.get('arch', 'arm64')}\"; else echo \"Darwin\"; fi\n",
    )
    _write_exec(mock_bin / "sw_vers", f"#!/usr/bin/env bash\necho \"{state.get('macos_version', '15.4')}\"\n")
    _write_exec(mock_bin / "scutil", "#!/usr/bin/env bash\necho 'test-mac'\n")
    _write_exec(mock_bin / "route", "#!/usr/bin/env bash\necho '   interface: en4'\n")

    creds_fail_flag = "1" if state.get("sunshine_creds_fails") else "0"
    brew_script = f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

state = json.loads(Path({str(state_file)!r}).read_text())
log = Path({str(log_file)!r})
apps = Path({str(apps)!r})
with log.open("a", encoding="utf-8") as fh:
    fh.write("brew " + " ".join(sys.argv[1:]) + "\\n")

args = sys.argv[1:]
if not args:
    sys.exit(0)
cmd = args[0]
if cmd == "shellenv":
    print(f'export PATH="{str(brew_prefix / "bin")}:$PATH"')
elif cmd == "--prefix":
    print({str(brew_prefix)!r})
elif cmd == "info":
    target = args[-1]
    sys.exit(0 if target in ("tailscale-app", "tailscale", "rustdesk", "moonlight", "betterdisplay") else 1)
elif cmd == "list":
    kind = "--cask" if "--cask" in args else "--formula"
    target = args[-1].split("/")[-1]
    installed = state.get("installed_casks", []) if kind == "--cask" else state.get("installed_formulae", [])
    sys.exit(0 if target in installed else 1)
elif cmd == "outdated":
    kind = "--cask" if "--cask" in args else "--formula"
    target = args[-1].split("/")[-1]
    outdated = state.get("outdated_casks", []) if kind == "--cask" else state.get("outdated_formulae", [])
    if target in outdated:
        print(target)
elif cmd in ("install", "upgrade"):
    target = args[-1].split("/")[-1]
    if "--adopt" in args and state.get("adopt_fails"):
        sys.exit(1)
    if target == "betterdisplay":
        (apps / "BetterDisplay.app" / "Contents" / "MacOS").mkdir(parents=True, exist_ok=True)
        bd = apps / "BetterDisplay.app" / "Contents" / "MacOS" / "BetterDisplay"
        bd.write_text("#!/usr/bin/env bash\\nexit 0\\n")
        bd.chmod(0o755)
    elif target in ("rustdesk", "moonlight", "tailscale-app", "tailscale"):
        app_map = {{"rustdesk": "RustDesk.app", "moonlight": "Moonlight.app", "tailscale-app": "Tailscale.app", "tailscale": "Tailscale.app"}}
        app_dir = apps / app_map[target] / "Contents" / "MacOS"
        app_dir.mkdir(parents=True, exist_ok=True)
        if target in ("tailscale-app", "tailscale"):
            ts = app_dir / "Tailscale"
            ts.write_text("#!/usr/bin/env bash\\nif [ \\"$1\\" = \\"ip\\" ]; then [ -n " + repr(state.get("tailscale_ip", "100.64.0.10")) + " ] && echo " + repr(state.get("tailscale_ip", "100.64.0.10")) + "; fi\\n")
            ts.chmod(0o755)
    elif target == "sunshine":
        sb = Path({str(brew_prefix / "opt" / "sunshine" / "bin" / "sunshine")!r})
        sb.parent.mkdir(parents=True, exist_ok=True)
        sb.write_text("#!/usr/bin/env bash\\nif [ \\"$1\\" = \\"--creds\\" ]; then [ " + {creds_fail_flag!r} + " = \\"1\\" ] && exit 1; echo '{{\\"password\\":\\"hashed\\"}}' > \\"$(dirname \\"$4\\")/sunshine_state.json\\"; fi\\n")
        sb.chmod(0o755)
"""

    if state.get("preinstall_brew", True):
        _write_exec(brew_prefix / "bin" / "brew", brew_script)

    _write_exec(
        mock_bin / "xcode-select",
        f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path
sf = Path({str(state_file)!r})
st = json.loads(sf.read_text())
with Path({str(log_file)!r}).open("a") as fh:
    fh.write("xcode-select " + " ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:] == ["-p"]:
    if st.get("has_clt", True):
        print("/Library/Developer/CommandLineTools")
        sys.exit(0)
    sys.exit(2)
""",
    )
    _write_exec(
        mock_bin / "softwareupdate",
        f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path
sf = Path({str(state_file)!r})
st = json.loads(sf.read_text())
with Path({str(log_file)!r}).open("a") as fh:
    fh.write("softwareupdate " + " ".join(sys.argv[1:]) + "\\n")
if "-l" in sys.argv:
    print("   * Label: Command Line Tools for Xcode-16.0")
elif "-i" in sys.argv:
    st["has_clt"] = True
    sf.write_text(json.dumps(st))
""",
    )
    brew_dest = str(brew_prefix / "bin" / "brew")
    installer_payload = f"#!/usr/bin/env bash\ncat << 'BEOF' > {brew_dest!r}\n{brew_script}BEOF\nchmod +x {brew_dest!r}\n"
    _write_exec(
        mock_bin / "curl",
        f"#!/usr/bin/env python3\nimport sys\nfrom pathlib import Path\nwith Path({str(log_file)!r}).open('a') as fh:\n    fh.write('curl ' + ' '.join(sys.argv[1:]) + '\\n')\nprint({installer_payload!r})\n",
    )
    _write_exec(
        mock_bin / "lsof",
        f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path
st = json.loads(Path({str(state_file)!r}).read_text())
joined = " ".join(sys.argv[1:])
ports = st.get("listen_ports", []) if "LISTEN" in joined else st.get("active_ports", [])
for p in ports:
    if p in joined:
        print(f"proc 123 user 10u IPv4 0x1 0t0 TCP 100.64.0.10:{{p}}")
        sys.exit(0)
sys.exit(1)
""",
    )
    _write_exec(
        mock_bin / "betterdisplaycli",
        "#!/usr/bin/env bash\nif [ \"$1\" = \"get\" ]; then echo '[{\"name\": \"test-mac-HiDPI\"}]'; fi\nexit 0\n",
    )
    _write_exec(
        mock_bin / "launchctl",
        f"#!/usr/bin/env bash\necho \"launchctl $*\" >> {str(log_file)!r}\nif [ \"$1\" = \"print\" ]; then exit 1; fi\nexit 0\n",
    )
    _write_exec(
        mock_bin / "pgrep",
        f"#!/usr/bin/env python3\nimport json, sys\nfrom pathlib import Path\nst = json.loads(Path({str(state_file)!r}).read_text())\nprocs = st.get('running_procs', [])\ntarget = sys.argv[-1].lower()\nsys.exit(0 if any(target in p.lower() for p in procs) else 1)\n",
    )
    _write_exec(
        mock_bin / "ioreg",
        f"#!/usr/bin/env python3\nimport json\nfrom pathlib import Path\nprint(json.loads(Path({str(state_file)!r}).read_text()).get('ioreg_output', ''))\n",
    )
    _write_exec(
        mock_bin / "system_profiler",
        f"""#!/usr/bin/env python3
import json
from pathlib import Path
st = json.loads(Path({str(state_file)!r}).read_text())
cnt = st.get("online_displays", 1)
for idx in range(cnt):
    print(f"Display {{idx}}: UI Looks like: 1440 x 900 @ 60.00Hz Retina Online: Yes")
""",
    )
    _write_exec(
        mock_bin / "security",
        f"#!/usr/bin/env bash\necho \"security $*\" >> {str(log_file)!r}\nexit 0\n",
    )
    _write_exec(
        mock_bin / "ipconfig",
        f"#!/usr/bin/env bash\nif [ \"$1\" = \"getifaddr\" ] && [ \"$2\" = \"en4\" ]; then echo \"{state.get('lan_ip', '')}\"; fi\n",
    )
    for noop in ("open", "osascript", "defaults", "killall", "pkgutil"):
        _write_exec(mock_bin / noop, "#!/usr/bin/env bash\nexit 0\n")

    env = {
        "HOME": str(home),
        "PATH": f"{mock_bin}:{brew_prefix / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin",
        "MESH_APPS_DIR": str(apps),
        "MESH_ROOT_DIR": str(sys_root),
        "MESH_MIHOMO_SOCK": str(root / "nonexistent-mihomo.sock"),
        "MESH_DISABLE_SYSTEM_BREW": "1",
        "MESH_SKIP_OPEN": "1",
    }
    return env, log_file


class MeshConfigAndScriptsTests(unittest.TestCase):
    def test_patch_clash_yaml_inline_empty_unquoted_off_rules_prepend_and_missing_sections(self):
        # 1. Runtime clash-verge.yaml: empty inline lists, unquoted off, MATCH catch-all in rules
        runtime_cfg = (
            "mode: rule\n"
            "find-process-mode: off\n"
            "hosts:\n"
            "  mac-mini.example-net.ts.net: 100.64.0.10\n"
            "  printer.lan: 192.168.1.50\n"
            "tun:\n"
            "  enable: true\n"
            "  route-exclude-address: []\n"
            "dns:\n"
            "  enable: true\n"
            "  fake-ip-filter: []\n"
            "rules:\n"
            "  - MATCH,PROXY\n"
        )
        out = patch_clash_yaml_text(runtime_cfg, include_rules=True, rules_key="rules")
        self.assertIn("find-process-mode: 'off'", out)
        self.assertNotIn(": []", out)
        self.assertIn("    - 100.64.0.0/10\n", out)
        self.assertIn("    - fd7a:115c:a1e0::/48\n", out)
        self.assertNotIn("mac-mini.example-net.ts.net", out)
        self.assertIn("printer.lan: 192.168.1.50", out)
        self.assertIn("'+.ts.net': 100.100.100.100", out)
        # Rules MUST be prepended BEFORE MATCH,PROXY
        self.assertLess(out.index("IP-CIDR,100.64.0.0/10,DIRECT,no-resolve"), out.index("MATCH,PROXY"))
        self.assertEqual(out, patch_clash_yaml_text(out, include_rules=True, rules_key="rules"))

        # 2. Sparse Merge.yaml missing tun: and dns: completely
        sparse_merge = "prepend-rules:\n- DOMAIN-SUFFIX,example.com,DIRECT\n"
        out_merge = patch_clash_yaml_text(sparse_merge, include_rules=True, rules_key="prepend-rules")
        self.assertIn("tun:\n  route-exclude-address:", out_merge)
        self.assertIn("dns:\n  fake-ip-filter:", out_merge)
        self.assertIn("nameserver-policy:\n    '+.ts.net': 100.100.100.100", out_merge)
        self.assertIn("DST-PORT,41641,DIRECT", out_merge)

    def test_patch_clash_yaml_removes_empty_hosts_block_completely(self):
        sample = "hosts:\n  node-a.example.ts.net: 100.64.0.2\ntun:\n  enable: true\n"
        out = patch_clash_yaml_text(sample, include_rules=False)
        self.assertNotIn("hosts:", out)
        self.assertIn("100.64.0.0/10", out)
        self.assertNotIn("prepend-rules:", out)

    def test_patch_sunshine_conf_enforces_mtu_realtime_and_csrf(self):
        existing = "sunshine_name = MyMac\npacketsize = 1392\nhevc_mode = 2\n"
        out = patch_sunshine_conf_text(
            existing,
            host_label="MyMac",
            csrf_origins="https://100.64.0.10:47990,https://192.168.1.50:47990",
        )
        self.assertIn("packetsize = 1024", out)
        self.assertNotIn("packetsize = 1392", out)
        self.assertIn("vt_realtime = enabled", out)
        self.assertIn("fec_percentage = 20", out)
        self.assertIn("csrf_allowed_origins = https://100.64.0.10:47990,https://192.168.1.50:47990", out)

    def test_patch_rustdesk_sections_and_ssh_config(self):
        # Empty RustDesk2.toml creates [options]
        rd_empty = patch_rustdesk_toml_text("")
        self.assertTrue(rd_empty.startswith("[options]\n"))
        self.assertIn("direct-access-port = '21118'", rd_empty)

        # Multi-section RustDesk2.toml preserves other sections & puts keys strictly under [options]
        rd_multi = (
            "rendezvous_server = 'example'\n\n"
            "[options]\n"
            "direct-server = 'N'\n\n"
            "[ui]\n"
            "theme = 'dark'\n"
        )
        rd_out = patch_rustdesk_toml_text(rd_multi)
        self.assertLess(rd_out.index("direct-server = 'Y'"), rd_out.index("[ui]"))
        self.assertLess(rd_out.index("codec-preference = 'h264'"), rd_out.index("[ui]"))
        self.assertIn("theme = 'dark'", rd_out)
        self.assertEqual(rd_out, patch_rustdesk_toml_text(rd_out))

        ssh1 = patch_ssh_config_text("Host dev\n  HostName 100.64.0.10\n")
        self.assertIn("ServerAliveInterval 15", ssh1)
        self.assertEqual(ssh1, patch_ssh_config_text(ssh1))

    def test_sanitization_gate_comprehensive_coverage_and_clean_repo(self):
        clean_issues = scan_repo(REPO_ROOT, include_untracked=True, check_git_history=True)
        self.assertEqual(clean_issues, [], f"Repo sanitization failed: {clean_issues}")

        leaks = [
            (("path = /Users" + "/alice/Library").encode(), "doc.md", "personal-macos-home"),
            (("path = /Volumes" + "/SecretDrive/data").encode(), "doc.md", "mounted-volume-name"),
            (("net = tail" + "abc123.ts.net").encode(), "doc.md", "real-tailnet-id"),
            (b"ip = 100." + b"88.12.34", "doc.md", "non-doc-cgnat-ip"),
            (b"lan = 192." + b"168.50.10", "doc.md", "non-doc-private-lan-ip"),
            (b"mail = dev" + b"@company.org", "doc.md", "personal-email"),
            (b"id = 123e4567" + b"-e89b-12d3-a456-426614174000", "doc.md", "hardware-uuid"),
            (b"mac = aa:bb:" + b"cc:dd:ee:ff", "doc.md", "mac-address"),
            (("ghp_" + "0123456789abcdefghij012345").encode(), "doc.md", "credential-token"),
            (("vl" + "ess://12345@example.com:443").encode(), "doc.md", "proxy-share-uri"),
            (("prox" + "ies:\n  - name: node").encode(), "clash.yaml", "clash-proxy-nodes-section"),
            (b"log", "run.log", "forbidden-artifact-suffix"),
        ]
        for payload, rel, expected_rule in leaks:
            found = {i["rule"] for i in scan_bytes(payload, rel)}
            self.assertIn(expected_rule, found, f"Missed {expected_rule} for {payload!r}")

        chunk_data = b"Author=/Users" + b"/alice"
        png_meta = (
            b"\x89PNG\r\n\x1a\n"
            + struct.pack(">I4s", len(chunk_data), b"tEXt")
            + chunk_data
            + b"\x00\x00\x00\x00"
            + struct.pack(">I4s", 0, b"IEND")
            + b"\x00\x00\x00\x00"
        )
        png_rules = {i["rule"] for i in scan_bytes(png_meta, "img.png")}
        self.assertIn("png-metadata-tEXt", png_rules)

    def test_sanitization_skips_only_synthetic_github_pr_preview_merge_commits(self):
        import os

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            base_env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "bot",
                "GIT_AUTHOR_EMAIL": "1+bot@users.noreply.github.com",
                "GIT_COMMITTER_NAME": "bot",
                "GIT_COMMITTER_EMAIL": "1+bot@users.noreply.github.com",
            }
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, env=base_env, check=True, capture_output=True)
            (repo / "README.md").write_text("clean\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=repo, env=base_env, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, env=base_env, check=True, capture_output=True)
            base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

            subprocess.run(["git", "checkout", "-b", "feat"], cwd=repo, env=base_env, check=True, capture_output=True)
            (repo / "feat.txt").write_text("clean feat\n", encoding="utf-8")
            subprocess.run(["git", "add", "feat.txt"], cwd=repo, env=base_env, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "feat commit"], cwd=repo, env=base_env, check=True, capture_output=True)
            head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

            # Synthetic 2-parent GitHub PR preview merge commit must be skipped
            subprocess.run(["git", "checkout", "main"], cwd=repo, env=base_env, check=True, capture_output=True)
            synth_env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "Tester",
                "GIT_AUTHOR_EMAIL": "dev" + "@company.org",
                "GIT_COMMITTER_NAME": "GitHub",
                "GIT_COMMITTER_EMAIL": "noreply" + "@github.com",
            }
            subprocess.run(
                ["git", "merge", "--no-ff", "-m", f"Merge {head_sha} into {base_sha}", "feat"],
                cwd=repo,
                env=synth_env,
                check=True,
                capture_output=True,
            )
            self.assertEqual(scan_git_history(repo), [])

            # Shallow clone (`--depth=1`, as in actions/checkout default) omits `%P` due to graft
            shallow_repo = Path(tmp) / "shallow_repo"
            subprocess.run(
                ["git", "clone", "--depth=1", f"file://{repo}", str(shallow_repo)],
                check=True,
                capture_output=True,
            )
            self.assertEqual(scan_git_history(shallow_repo), [])

            # Real commit with a personal email must still be flagged
            real_env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "Tester",
                "GIT_AUTHOR_EMAIL": "dev" + "@company.org",
                "GIT_COMMITTER_NAME": "Tester",
                "GIT_COMMITTER_EMAIL": "dev" + "@company.org",
            }
            (repo / "next.txt").write_text("next\n", encoding="utf-8")
            subprocess.run(["git", "add", "next.txt"], cwd=repo, env=real_env, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "real commit"], cwd=repo, env=real_env, check=True, capture_output=True)
            rules = {i["rule"] for i in scan_git_history(repo)}
            self.assertIn("personal-email", rules)

    def test_setup_bootstraps_clt_and_homebrew_and_installs_headless_stack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env, log_file = _build_mock_sandbox(
                root,
                {
                    "arch": "arm64",
                    "has_clt": False,
                    "preinstall_brew": False,
                    "installed_casks": [],
                    "installed_formulae": [],
                    "outdated_casks": [],
                    "outdated_formulae": [],
                    "lan_ip": "192.168.1.50",
                },
            )
            cv_dir = Path(env["HOME"]) / "Library/Application Support/io.github.clash-verge-rev.clash-verge-rev"
            cv_dir.mkdir(parents=True)
            (cv_dir / "clash-verge.yaml").write_text("find-process-mode: off\ntun:\n  enable: true\n  route-exclude-address: []\ndns:\n  enable: true\nrules:\n  - MATCH,PROXY\n")

            proc = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "setup-mac-remote-mesh.sh"), "--headless-hidpi"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            calls = log_file.read_text(encoding="utf-8")
            self.assertIn("softwareupdate -i Command Line Tools", calls)
            self.assertIn("curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh", calls)
            self.assertIn("brew update --quiet", calls)
            self.assertIn("brew tap lizardbyte/homebrew", calls)
            self.assertIn("brew trust --tap lizardbyte/homebrew", calls)
            for cask in ("tailscale-app", "rustdesk", "moonlight", "betterdisplay"):
                self.assertIn(f"brew install --cask --appdir={env['MESH_APPS_DIR']} {cask}", calls)
            self.assertIn("brew install lizardbyte/homebrew/sunshine", calls)
            # Headless installs display-keepawake LaunchAgent and populates [options] + wired en4 IP
            self.assertTrue((Path(env["HOME"]) / "Library/LaunchAgents/ai.home.display-keepawake.plist").exists())
            self.assertIn("[options]\ndirect-server = 'Y'", (Path(env["HOME"]) / "Library/Preferences/com.carriez.RustDesk/RustDesk2.toml").read_text())
            sun_conf = (Path(env["HOME"]) / ".config/sunshine/sunshine.conf").read_text()
            self.assertIn("https://100.64.0.10:47990,https://192.168.1.50:47990", sun_conf)

    def test_setup_upgrades_outdated_packages_and_protects_laptop_battery_and_creds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env, log_file = _build_mock_sandbox(
                root,
                {
                    "arch": "arm64",
                    "has_clt": True,
                    "preinstall_brew": True,
                    "installed_casks": ["moonlight"],
                    "installed_formulae": ["sunshine"],
                    "outdated_casks": ["moonlight"],
                    "outdated_formulae": ["sunshine"],
                    "adopt_fails": True,
                    "sunshine_creds_fails": True,  # Ensures Keychain is NOT written if --creds fails
                    "tailscale_ip": "",  # Unauthenticated Tailscale emits ACTION REQUIRED
                },
            )
            (Path(env["MESH_APPS_DIR"]) / "RustDesk.app" / "Contents").mkdir(parents=True)
            mas_ts = Path(env["MESH_APPS_DIR"]) / "Tailscale.app" / "Contents" / "_MASReceipt"
            mas_ts.mkdir(parents=True)
            (mas_ts / "receipt").write_bytes(b"mas")

            proc = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "setup-mac-remote-mesh.sh"), "--no-brew-update"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            calls = log_file.read_text(encoding="utf-8")
            self.assertIn("brew upgrade --cask --greedy-auto-updates moonlight", calls)
            self.assertIn("brew upgrade lizardbyte/homebrew/sunshine", calls)
            self.assertIn("--adopt rustdesk", calls)
            self.assertIn("--force rustdesk", calls)
            self.assertNotIn("install --cask --appdir=" + env["MESH_APPS_DIR"] + " tailscale", calls)
            # Non-headless laptop must NOT install battery-draining caffeinate keepawake!
            self.assertFalse((Path(env["HOME"]) / "Library/LaunchAgents/ai.home.display-keepawake.plist").exists())
            # Keychain must NOT be updated when sunshine --creds fails
            self.assertNotIn("security add-generic-password", calls)
            # Warns to sign in to Tailscale
            self.assertIn("[ACTION REQUIRED] Tailscale is not signed in yet", proc.stdout)

    def test_setup_client_only_live_session_and_intel_x86_64_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env, log_file = _build_mock_sandbox(
                root,
                {
                    "arch": "arm64",
                    "has_clt": True,
                    "preinstall_brew": True,
                    "installed_casks": ["tailscale-app", "rustdesk", "moonlight"],
                    "outdated_casks": ["rustdesk"],
                    "active_ports": ["21118"],
                },
            )
            proc1 = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "setup-mac-remote-mesh.sh"), "--client-only", "--no-brew-update"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc1.returncode, 0, proc1.stdout + "\n" + proc1.stderr)
            calls1 = log_file.read_text(encoding="utf-8")
            self.assertNotIn("brew upgrade --cask --greedy-auto-updates rustdesk", calls1)
            self.assertNotIn("sunshine", calls1)

            log_file.unlink()
            proc2 = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "setup-mac-remote-mesh.sh"), "--client-only", "--no-brew-update", "--force-upgrade"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc2.returncode, 0, proc2.stdout + "\n" + proc2.stderr)
            self.assertIn("brew upgrade --cask --greedy-auto-updates rustdesk", log_file.read_text())

        with tempfile.TemporaryDirectory() as tmp2:
            env_i, log_i = _build_mock_sandbox(Path(tmp2), {"arch": "x86_64"})
            proc_i = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "setup-mac-remote-mesh.sh"), "--no-brew-update"],
                env=env_i,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_i.returncode, 0, proc_i.stderr)
            self.assertNotIn("sunshine", log_i.read_text())
            self.assertEqual(
                subprocess.run(["bash", str(SCRIPTS_DIR / "setup-mac-remote-mesh.sh"), "--network-profile", "bad"], env=env_i, capture_output=True).returncode,
                2,
            )

    def test_pair_sunshine_pin_against_ephemeral_tls_server_and_missing_creds(self):
        openssl_bin = shutil.which("openssl")
        if not openssl_bin:
            self.skipTest("openssl unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            proc_missing = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "pair-sunshine-pin.sh"), "1234", "MacBook"],
                env={"HOME": tmp, "PATH": "/usr/bin:/bin"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_missing.returncode, 1)

            cert = Path(tmp) / "cert.pem"
            key = Path(tmp) / "key.pem"
            subprocess.run(
                [openssl_bin, "req", "-x509", "-newkey", "rsa:2048", "-keyout", str(key), "-out", str(cert), "-days", "1", "-nodes", "-subj", "/CN=127.0.0.1"],
                check=True,
                capture_output=True,
            )
            captured = {}

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, format, *args):  # noqa: A002
                    return

                def do_GET(self):  # noqa: N802
                    if self.path == "/api/pin":
                        body = json.dumps({"pairings": [{"id": "pair-99"}]}).encode()
                    elif self.path == "/api/csrf-token":
                        body = json.dumps({"csrf_token": "tok-xyz"}).encode()
                    else:
                        self.send_response(404)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def do_POST(self):  # noqa: N802
                    length = int(self.headers.get("Content-Length", "0"))
                    payload = json.loads(self.rfile.read(length).decode("utf-8"))
                    captured["payload"] = payload
                    captured["csrf"] = self.headers.get("X-CSRF-Token")
                    body = json.dumps({"status": payload.get("pin") == "4829"}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(certfile=str(cert), keyfile=str(key))
            server.socket = ctx.wrap_socket(server.socket, server_side=True)
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                env_ok = {
                    "HOME": tmp,
                    "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin",
                    "SUNSHINE_PASS": "secret-pass",
                    "SUNSHINE_API_URL": f"https://127.0.0.1:{server.server_address[1]}",
                }
                ok_proc = subprocess.run(["bash", str(SCRIPTS_DIR / "pair-sunshine-pin.sh"), "4829", "iPad-Pro"], env=env_ok, capture_output=True, text=True)
                self.assertEqual(ok_proc.returncode, 0, ok_proc.stderr)
                self.assertEqual(captured["payload"], {"pin": "4829", "name": "iPad-Pro", "pairing_id": "pair-99"})
                self.assertEqual(captured["csrf"], "tok-xyz")

                bad_proc = subprocess.run(["bash", str(SCRIPTS_DIR / "pair-sunshine-pin.sh"), "0000", "Bad"], env=env_ok, capture_output=True, text=True)
                self.assertNotEqual(bad_proc.returncode, 0)
            finally:
                server.shutdown()
                server.server_close()

    def test_remove_uuremote_blackout_guard_even_if_betterdisplay_process_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Even with BetterDisplay process alive, 1 online display must block uninstall!
            env, _ = _build_mock_sandbox(
                root,
                {
                    "ioreg_output": "UURemoteServer",
                    "online_displays": 1,
                    "running_procs": ["BetterDisplay"],
                },
            )
            env["MESH_ASSUME_ROOT"] = "1"
            uu_app = Path(env["MESH_APPS_DIR"]) / "UURemote.app"
            uu_app.mkdir(parents=True)
            uu_cache = Path(env["HOME"]) / "Library" / "Caches" / "com.netease.uuremote"
            uu_cache.mkdir(parents=True)
            uu_extra_dirs = [
                Path(env["HOME"]) / "Library" / "Application Support" / "com.netease.uuremote.updater",
                Path(env["HOME"]) / "Library" / "Application Support" / "com.netease.uuremote.server",
                Path(env["HOME"]) / "Library" / "Application Support" / "com.netease.uuremote.helper",
                Path(env["HOME"]) / "Library" / "Caches" / "com.netease.uuremote.server",
                Path(env["HOME"]) / "Library" / "Caches" / "com.netease.uuremote.updater",
            ]
            for d in uu_extra_dirs:
                d.mkdir(parents=True)
            sibling = Path(env["HOME"]) / "Library" / "Application Support" / "com.netease.other"
            sibling.mkdir(parents=True)

            blocked = subprocess.run(["bash", str(SCRIPTS_DIR / "remove-uuremote.sh")], env=env, capture_output=True, text=True)
            self.assertEqual(blocked.returncode, 1)
            self.assertIn("need >= 2 displays online", blocked.stderr)
            self.assertTrue(uu_app.exists())

            # Once >= 2 displays are online, uninstall succeeds
            (root / "state.json").write_text(json.dumps({"ioreg_output": "UURemoteServer", "online_displays": 2}), encoding="utf-8")
            cleaned = subprocess.run(["bash", str(SCRIPTS_DIR / "remove-uuremote.sh")], env=env, capture_output=True, text=True)
            self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
            self.assertFalse(uu_app.exists())
            self.assertFalse(uu_cache.exists())
            for d in uu_extra_dirs:
                self.assertFalse(d.exists(), f"residual UURemote dir not removed: {d}")
            self.assertTrue(sibling.exists(), "unrelated sibling directory must be preserved")

    def test_shell_scripts_syntax_help_and_doctor_diagnostics(self):
        scripts = sorted(SCRIPTS_DIR.glob("*.sh"))
        self.assertGreaterEqual(len(scripts), 4)
        for script in scripts:
            self.assertEqual(subprocess.run(["bash", "-n", str(script)], capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run(["bash", str(script), "--help"], capture_output=True).returncode, 0)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env, _ = _build_mock_sandbox(root, {"arch": "arm64", "listen_ports": ["21118", "47990"]})
            ts = Path(env["MESH_APPS_DIR"]) / "Tailscale.app" / "Contents" / "MacOS" / "Tailscale"
            ts.parent.mkdir(parents=True, exist_ok=True)
            _write_exec(
                ts,
                "#!/usr/bin/env bash\n"
                "if [ \"$1\" = \"ip\" ]; then echo '100.64.0.10';\n"
                "elif [ \"$1\" = \"status\" ]; then echo '100.64.0.20 direct';\n"
                "elif [ \"$1\" = \"debug\" ] && [ \"$2\" = \"netmap\" ]; then echo '{\"PacketFilter\": [{\"Srcs\": [\"*\"]}], \"PacketFilterRules\": [\"rule1\"]}'; fi\n",
            )
            rd = Path(env["HOME"]) / "Library/Preferences/com.carriez.RustDesk/RustDesk2.toml"
            rd.parent.mkdir(parents=True)
            rd.write_text("[options]\ndirect-server = 'Y'\ndirect-access-port = '21118'\n")
            sun = Path(env["HOME"]) / ".config/sunshine/sunshine.conf"
            sun.parent.mkdir(parents=True)
            sun.write_text("packetsize = 1024\nvt_realtime = enabled\nfec_percentage = 20\ncsrf_allowed_origins = https://100.64.0.10:47990\n")

            proc = subprocess.run(["bash", str(SCRIPTS_DIR / "doctor-remote-mesh.sh")], env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("[OK]   Tailscale ACL PacketFilter active", proc.stdout)
            self.assertIn("[OK]   RustDesk direct port :21118 is actively listening.", proc.stdout)
            self.assertIn("[OK]   Sunshine: csrf_allowed_origins configured.", proc.stdout)
            self.assertNotIn("local-ip-addr points to Clash Fake-IP", proc.stdout)
            self.assertNotIn("missing fec_percentage=20", proc.stdout)

            # Empty PacketFilter, Fake-IP in RustDesk2.toml, missing fec_percentage & Tailscale IP -> WARN
            _write_exec(
                ts,
                "#!/usr/bin/env bash\n"
                "if [ \"$1\" = \"ip\" ]; then echo '100.64.0.10';\n"
                "elif [ \"$1\" = \"status\" ]; then echo '100.64.0.20 direct';\n"
                "elif [ \"$1\" = \"debug\" ] && [ \"$2\" = \"netmap\" ]; then echo '{\"PacketFilter\": [], \"PacketFilterRules\": null}'; fi\n",
            )
            rd.write_text("[options]\ndirect-server = 'Y'\ndirect-access-port = '21118'\nlocal-ip-addr = '198.18.0.1'\n")
            sun.write_text("packetsize = 1024\nvt_realtime = enabled\ncsrf_allowed_origins = https://192.168.1.10:47990\n")
            proc2 = subprocess.run(["bash", str(SCRIPTS_DIR / "doctor-remote-mesh.sh")], env=env, capture_output=True, text=True)
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertIn("[WARN] Tailscale ACL PacketFilter is empty", proc2.stdout)
            self.assertIn("[WARN] RustDesk2.toml local-ip-addr points to Clash Fake-IP", proc2.stdout)
            self.assertIn("[WARN] Sunshine: missing fec_percentage=20", proc2.stdout)
            self.assertIn("[WARN] Sunshine: csrf_allowed_origins missing current Tailscale IP", proc2.stdout)

    def test_setup_warns_non_blocking_when_tailscale_packet_filter_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env, _ = _build_mock_sandbox(
                root,
                {
                    "arch": "arm64",
                    "has_clt": True,
                    "preinstall_brew": True,
                    "installed_casks": ["tailscale-app", "rustdesk", "moonlight"],
                },
            )
            ts = Path(env["MESH_APPS_DIR"]) / "Tailscale.app" / "Contents" / "MacOS" / "Tailscale"
            ts.parent.mkdir(parents=True, exist_ok=True)
            _write_exec(
                ts,
                "#!/usr/bin/env bash\n"
                "if [ \"$1\" = \"ip\" ]; then echo '100.64.0.10';\n"
                "elif [ \"$1\" = \"debug\" ] && [ \"$2\" = \"netmap\" ]; then echo '{\"PacketFilter\": [], \"PacketFilterRules\": null}'; fi\n",
            )
            proc = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "setup-mac-remote-mesh.sh"), "--client-only", "--no-brew-update"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            self.assertIn("Tailscale ACL PacketFilter for this host is empty", proc.stderr)


if __name__ == "__main__":
    unittest.main()
