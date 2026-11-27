#!/usr/bin/env python3
"""Pure Python 3 stdlib idempotent config patchers for mac-remote-mesh."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

TS_CIDRS = ("100.64.0.0/10", "fd7a:115c:a1e0::/48")
FAKE_IP_FILTERS = ("+.ts.net", "+.tailscale.com", "+.tailscale.io", "stun.*")
PREPEND_RULES = (
    "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",
    "IP-CIDR6,fd7a:115c:a1e0::/48,DIRECT,no-resolve",
    "DOMAIN-SUFFIX,ts.net,DIRECT",
    "DOMAIN-SUFFIX,tailscale.com,DIRECT",
    "DOMAIN-SUFFIX,tailscale.io,DIRECT",
    "DST-PORT,41641,DIRECT",
    "DST-PORT,3478,DIRECT",
    "DST-PORT,21115-21119,DIRECT",
)


def _format_yaml_item(pad: str, item: str) -> str:
    return f"{pad}- '{item}'\n" if item.startswith(("+", "*")) else f"{pad}- {item}\n"


def _insert_yaml_list_items(
    lines: list[str],
    section_key: str,
    required_items: tuple[str, ...],
    parent_key: str | None = None,
    *,
    prepend_existing: bool = False,
) -> list[str]:
    """Idempotently ensure `required_items` exist under a YAML sequence section."""
    in_parent = parent_key is None
    in_section = False
    section_indent = 0
    section_line_idx: int | None = None
    inline_items: list[str] | None = None
    has_section = False
    section_end_idx: int | None = None
    has_parent = parent_key is None
    parent_end_idx: int | None = None
    existing: list[str] = []
    item_indent_str: str | None = None

    for idx, ln in enumerate(lines):
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(ln) - len(ln.lstrip(" "))

        if parent_key is not None and indent == 0:
            if re.match(rf"^{re.escape(parent_key)}:\s*(#.*)?$", stripped):
                has_parent = True
                in_parent = True
                parent_end_idx = idx + 1
                continue
            elif in_parent:
                in_parent = False
                in_section = False

        if not in_parent:
            continue

        if parent_key is not None:
            parent_end_idx = idx + 1

        if in_section and indent <= section_indent and not stripped.startswith("-"):
            in_section = False

        if re.match(rf"^{re.escape(section_key)}:\s*", stripped):
            has_section = True
            section_line_idx = idx
            section_indent = indent
            section_end_idx = idx + 1
            inline = stripped.split(":", 1)[1].strip()
            if inline.startswith("[") and inline.endswith("]"):
                parsed_inline = [x.strip().strip("'\"") for x in inline[1:-1].split(",") if x.strip()]
                existing.extend(parsed_inline)
                inline_items = parsed_inline
                in_section = False
            else:
                in_section = True
            continue

        if in_section:
            if indent >= section_indent and stripped.startswith("-"):
                existing.append(stripped[1:].strip().strip("'\""))
                section_end_idx = idx + 1
                item_indent_str = " " * indent
            elif indent <= section_indent:
                in_section = False

    missing = [item for item in required_items if item not in existing]
    if not missing:
        return lines

    # Convert inline list (`key: []` or `key: [a]`) into valid block sequence
    if has_section and section_line_idx is not None and inline_items is not None:
        key_pad = " " * section_indent
        item_pad = " " * (section_indent + 2)
        ordered = (missing + inline_items) if prepend_existing else (inline_items + missing)
        block = [f"{key_pad}{section_key}:\n"] + [_format_yaml_item(item_pad, x) for x in ordered]
        return lines[:section_line_idx] + block + lines[section_line_idx + 1 :]

    if has_section and section_end_idx is not None and section_line_idx is not None:
        pad = item_indent_str if item_indent_str is not None else (" " * (section_indent + 2))
        insert_block = [_format_yaml_item(pad, item) for item in missing]
        insert_at = (section_line_idx + 1) if prepend_existing else section_end_idx
        return lines[:insert_at] + insert_block + lines[insert_at:]

    if parent_key is not None:
        sub_pad = "  "
        item_pad = "    "
        insert_block = [f"{sub_pad}{section_key}:\n"] + [_format_yaml_item(item_pad, item) for item in missing]
        if has_parent and parent_end_idx is not None:
            return lines[:parent_end_idx] + insert_block + lines[parent_end_idx:]
        prefix = ["\n"] if lines and not lines[-1].endswith("\n") else []
        return lines + prefix + [f"{parent_key}:\n"] + insert_block

    if not has_section:
        insert_block = [f"{section_key}:\n"] + [_format_yaml_item("", item) for item in missing]
        return lines + (["\n"] if lines and not lines[-1].endswith("\n") else []) + insert_block

    return lines


def _ensure_dns_nameserver_policy(lines: list[str], domain: str = "+.ts.net", target: str = "100.100.100.100") -> list[str]:
    """Ensure `dns.nameserver-policy` maps `domain` to Tailscale MagicDNS `target`."""
    in_dns = False
    has_dns = False
    dns_end_idx: int | None = None
    has_policy = False
    policy_indent = 2
    policy_end_idx: int | None = None
    in_policy = False
    already_mapped = False

    for idx, ln in enumerate(lines):
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(ln) - len(ln.lstrip(" "))
        if indent == 0:
            if re.match(r"^dns:\s*(#.*)?$", stripped):
                has_dns = True
                in_dns = True
                dns_end_idx = idx + 1
                continue
            elif in_dns:
                in_dns = False
                in_policy = False
        if not in_dns:
            continue
        dns_end_idx = idx + 1
        if re.match(r"^nameserver-policy:\s*", stripped):
            has_policy = True
            in_policy = True
            policy_indent = indent
            policy_end_idx = idx + 1
            continue
        if in_policy:
            if indent <= policy_indent:
                in_policy = False
            else:
                policy_end_idx = idx + 1
                key_part = stripped.split(":", 1)[0].strip().strip("'\"")
                if key_part == domain:
                    already_mapped = True

    if already_mapped:
        return lines
    if has_policy and policy_end_idx is not None:
        pad = " " * (policy_indent + 2)
        return lines[:policy_end_idx] + [f"{pad}'{domain}': {target}\n"] + lines[policy_end_idx:]
    if has_dns and dns_end_idx is not None:
        return lines[:dns_end_idx] + ["  nameserver-policy:\n", f"    '{domain}': {target}\n"] + lines[dns_end_idx:]
    prefix = ["\n"] if lines and not lines[-1].endswith("\n") else []
    return lines + prefix + ["dns:\n", "  nameserver-policy:\n", f"    '{domain}': {target}\n"]


def patch_clash_yaml_text(
    text: str,
    *,
    include_rules: bool = True,
    rules_key: str = "prepend-rules",
) -> str:
    """Idempotently patch Clash/Mihomo config text for Tailscale TUN coexistence."""
    lines = text.splitlines(keepends=True)

    # 1. Strip stale top-level static `hosts:` entries pointing to `.ts.net`
    cleaned: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if re.match(r"^hosts:\s*(#.*)?$", ln):
            block = []
            j = i + 1
            while j < len(lines) and (lines[j].startswith((" ", "\t")) or not lines[j].strip()):
                block.append(lines[j])
                j += 1
            kept = [b for b in block if b.strip() and not re.match(r"^\s*['\"]?[^#\s'\"]+\.ts\.net['\"]?\s*:", b)]
            if kept:
                cleaned.append(ln)
                cleaned.extend(kept)
            i = j
            continue
        cleaned.append(ln)
        i += 1
    lines = cleaned

    # 2. Fix unquoted YAML boolean/keyword `find-process-mode: false|off` -> `'off'`
    fixed_lines: list[str] = []
    for ln in lines:
        if re.match(r"^find-process-mode:\s*(false|False|off|OFF|Off)\s*(#.*)?$", ln):
            nl = "\n" if ln.endswith("\n") else ""
            fixed_lines.append("find-process-mode: 'off'" + nl)
        else:
            fixed_lines.append(ln)
    lines = fixed_lines

    # 3. TUN exclusions, DNS fake-ip-filter, MagicDNS policy, and optional direct rules
    lines = _insert_yaml_list_items(lines, "route-exclude-address", TS_CIDRS, parent_key="tun")
    lines = _insert_yaml_list_items(lines, "fake-ip-filter", FAKE_IP_FILTERS, parent_key="dns")
    lines = _ensure_dns_nameserver_policy(lines)
    if include_rules:
        lines = _insert_yaml_list_items(
            lines,
            rules_key,
            PREPEND_RULES,
            parent_key=None,
            prepend_existing=(rules_key == "rules"),
        )
    return "".join(lines)


def patch_sunshine_conf_text(text: str, host_label: str, csrf_origins: str = "") -> str:
    """Create or idempotently update Sunshine configuration for Tailscale 1280 MTU + Web UI CSRF."""
    lines = [ln for ln in text.splitlines() if ln.strip() or ln.startswith("#")]
    key_idx: dict[str, int] = {}
    for idx, ln in enumerate(lines):
        if "=" in ln and not ln.strip().startswith("#"):
            key_idx[ln.split("=", 1)[0].strip()] = idx

    base_defaults = {
        "sunshine_name": host_label,
        "origin_web_ui_allowed": "wan",
        "upnp": "disabled",
        "vt_coder": "hardware",
        "vt_software": "disabled",
        "vt_realtime": "enabled",
        "hevc_mode": "2",
        "av1_mode": "0",
        "packetsize": "1024",
        "fec_percentage": "20",
        "min_log_level": "info",
    }
    force_update_keys = {"vt_coder", "vt_software", "vt_realtime", "packetsize", "fec_percentage", "origin_web_ui_allowed"}
    if csrf_origins:
        base_defaults["csrf_allowed_origins"] = csrf_origins
        force_update_keys.add("csrf_allowed_origins")

    for k, v in base_defaults.items():
        if k in key_idx:
            if k in force_update_keys:
                lines[key_idx[k]] = f"{k} = {v}"
        else:
            lines.append(f"{k} = {v}")

    return "\n".join(lines) + "\n"


def patch_rustdesk_toml_text(text: str) -> str:
    """Ensure RustDesk2.toml places direct IP (:21118) + H.264 + dual password inside `[options]`."""
    lines = text.splitlines()
    desired = {
        "direct-server": "'Y'",
        "direct-access-port": "'21118'",
        "enable-lan-discovery": "'Y'",
        "codec-preference": "'h264'",
        "verification-method": "'use-both-passwords'",
    }

    opt_start: int | None = None
    opt_end = len(lines)
    in_options = False
    seen_in_options: dict[str, int] = {}

    for idx, ln in enumerate(lines):
        stripped = ln.strip()
        if re.match(r"^\[.*\]\s*(#.*)?$", stripped):
            sec_name = stripped.split("]", 1)[0][1:].strip()
            if sec_name == "options":
                opt_start = idx
                in_options = True
            elif in_options:
                opt_end = idx
                in_options = False
            continue
        if in_options and "=" in ln and not stripped.startswith("#"):
            seen_in_options[ln.split("=", 1)[0].strip()] = idx

    if opt_start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("[options]")
        for k, v in desired.items():
            lines.append(f"{k} = {v}")
        return "\n".join(lines).rstrip() + "\n"

    missing_lines = []
    for k, v in desired.items():
        if k in seen_in_options:
            lines[seen_in_options[k]] = f"{k} = {v}"
        else:
            missing_lines.append(f"{k} = {v}")

    if missing_lines:
        lines = lines[:opt_end] + missing_lines + lines[opt_end:]

    return "\n".join(lines).rstrip() + "\n"


def patch_ssh_config_text(text: str) -> str:
    """Ensure global SSH ServerAlive settings exist in ~/.ssh/config."""
    if re.search(r"^\s*ServerAliveInterval\s+\d+", text, re.MULTILINE):
        return text
    block = (
        "\n# Added by mac-remote-mesh: keep Tailscale SSH/SFTP sessions alive\n"
        "Host *\n"
        "  ServerAliveInterval 15\n"
        "  ServerAliveCountMax 3\n"
    )
    return (text.rstrip() + "\n" + block) if text.strip() else block.lstrip("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Patch mac-remote-mesh config files safely")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_clash = sub.add_parser("clash")
    p_clash.add_argument("file")
    p_clash.add_argument("--no-prepend-rules", action="store_true")
    p_clash.add_argument("--rules-key", default="prepend-rules", choices=("prepend-rules", "rules"))

    p_sun = sub.add_parser("sunshine")
    p_sun.add_argument("file")
    p_sun.add_argument("--host-label", required=True)
    p_sun.add_argument("--csrf-origins", default="")

    p_rd = sub.add_parser("rustdesk")
    p_rd.add_argument("file")

    p_ssh = sub.add_parser("ssh")
    p_ssh.add_argument("file")

    args = parser.parse_args(argv)
    target = Path(args.file)
    existing = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""

    if args.cmd == "clash":
        updated = patch_clash_yaml_text(
            existing,
            include_rules=not args.no_prepend_rules,
            rules_key=args.rules_key,
        )
    elif args.cmd == "sunshine":
        updated = patch_sunshine_conf_text(existing, args.host_label, args.csrf_origins)
    elif args.cmd == "rustdesk":
        updated = patch_rustdesk_toml_text(existing)
    elif args.cmd == "ssh":
        updated = patch_ssh_config_text(existing)
    else:
        return 2

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(updated, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
