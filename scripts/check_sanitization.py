#!/usr/bin/env python3
"""Universal zero-fingerprint privacy & sanitization gate for mac-remote-mesh."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys

FORBIDDEN_SUFFIXES = {
    ".sqlite",
    ".db",
    ".jsonl",
    ".bundle",
    ".log",
    ".tar",
    ".gz",
    ".zip",
    ".pem",
    ".key",
    ".p12",
    ".mobileprovision",
}
BINARY_MEDIA_SUFFIXES = {".png", ".gif"}
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
PNG_FORBIDDEN_META_CHUNKS = {b"tEXt", b"zTXt", b"iTXt", b"eXIf"}
GITHUB_PR_PREVIEW_MERGE_RE = re.compile(r"^Merge [0-9a-f]{40} into [0-9a-f]{40}$")

# Structural patterns applied to all files (zero personal literals embedded)
BINARY_SAFE_PATTERNS = {
    "private-key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"),
    "credential-token": re.compile(
        rb"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,})"
    ),
    "personal-macos-home": re.compile(rb"/" + rb"Users/[A-Za-z0-9_.-]+"),
    "personal-linux-home": re.compile(rb"/" + rb"home/(?!runner\b)[A-Za-z0-9_.-]+"),
    "mounted-volume-name": re.compile(rb"/" + rb"Volumes/[A-Za-z0-9_.-]+"),
    "real-tailnet-id": re.compile(rb"\btail[0-9a-f]{5,8}\b", re.IGNORECASE),
    "proxy-share-uri": re.compile(
        rb"\b(?:vmess|vless|trojan|hysteria2?|hy2|tuic|ssr?)://[A-Za-z0-9+/=_.:?%&@-]{8,}",
        re.IGNORECASE,
    ),
}

# Structural patterns applied strictly to UTF-8 text lines
TEXT_PATTERNS = {
    # Disallow any 100.64.0.0/10 address except RFC 6598 cidr, MagicDNS 100.100.100.100, and 100.64.0.x examples
    "non-doc-cgnat-ip": re.compile(
        r"\b100\.(?!64\.0\.(?:[0-9]|[1-9][0-9]|1[0-9]{2}|2[0-4][0-9]|25[0-5])\b|64\.0\.0/10\b|100\.100\.100\b)"
        r"(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}(?:/\d{1,2})?\b"
    ),
    # Disallow private RFC1918 LAN IPs except 192.168.1.x documentation examples
    "non-doc-private-lan-ip": re.compile(
        r"\b(?:"
        r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
        r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
        r"|192\.168\.(?!1\.(?:[0-9]|[1-9][0-9]|1[0-9]{2}|2[0-4][0-9]|25[0-5])\b|0\.0/16\b)\d{1,3}\.\d{1,3}"
        r")\b"
    ),
    "personal-email": re.compile(
        r"[A-Za-z0-9._%+-]+@(?!users\.noreply\.github\.com\b|example\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    ),
    "hardware-uuid": re.compile(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
    ),
    "mac-address": re.compile(r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b"),
    "clash-proxy-nodes-section": re.compile(r"^(?:proxies|proxy-providers):\s*(?:#.*)?$", re.MULTILINE),
}


def _scan_png_metadata(content: bytes, rel_path: str) -> list[dict[str, str]]:
    """Flag embedded PNG text/EXIF chunks that can leak local paths or usernames."""
    if not content.startswith(PNG_MAGIC):
        return []
    issues: list[dict[str, str]] = []
    pos = len(PNG_MAGIC)
    while pos + 8 <= len(content):
        length, ctype = struct.unpack(">I4s", content[pos : pos + 8])
        if ctype in PNG_FORBIDDEN_META_CHUNKS:
            issues.append({"file": rel_path, "rule": f"png-metadata-{ctype.decode('ascii')}"})
        pos += 12 + length
        if ctype == b"IEND":
            break
    return issues


def scan_text(text: str, rel_path: str) -> list[dict[str, str]]:
    """Run UTF-8 structural privacy patterns over text content."""
    issues: list[dict[str, str]] = []
    for label, pattern in TEXT_PATTERNS.items():
        if pattern.search(text):
            issues.append({"file": rel_path, "rule": label})
    return issues


def scan_bytes(content: bytes, rel_path: str) -> list[dict[str, str]]:
    """Return rule violations for a given file payload."""
    issues: list[dict[str, str]] = []
    suffix = Path(rel_path).suffix.lower()
    if suffix in FORBIDDEN_SUFFIXES:
        issues.append({"file": rel_path, "rule": "forbidden-artifact-suffix"})
    for label, pattern in BINARY_SAFE_PATTERNS.items():
        if pattern.search(content):
            issues.append({"file": rel_path, "rule": label})
    if suffix == ".png":
        issues.extend(_scan_png_metadata(content, rel_path))
    if suffix not in BINARY_MEDIA_SUFFIXES:
        issues.extend(scan_text(content.decode("utf-8", errors="replace"), rel_path))
    return issues


def scan_git_history(root: Path) -> list[dict[str, str]]:
    """Scan commit authors, messages, and non-media diffs across all git history."""
    issues: list[dict[str, str]] = []
    if not (root / ".git").exists():
        return issues

    raw_meta = subprocess.run(
        ["git", "log", "HEAD", "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%P%x1f%s%x1f%B%x1e"],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8", errors="replace")
    scanned_records: list[str] = []
    for record in raw_meta.split("\x1e"):
        record = record.lstrip("\n")
        if not record:
            continue
        fields = record.split("\x1f", 7)
        if len(fields) != 8:
            scanned_records.append(record)
            continue
        sha, an, ae, cn, ce, parents, subject, body = fields
        # GitHub Actions pull_request checkouts use a synthetic 2-parent merge commit authored
        # with the PR opener's account email and committed by GitHub's noreply committer.
        # Under `--depth=1` shallow clones (actions/checkout default), `%P` is empty due to grafts.
        if (
            (not parents.strip() or len(parents.split()) == 2)
            and cn == "GitHub"
            and ce == ("noreply@" + "github.com")
            and GITHUB_PR_PREVIEW_MERGE_RE.match(subject.strip()) is not None
            and body.strip() == subject.strip()
        ):
            continue
        scanned_records.append(f"{sha} {an} <{ae}>\n{body}")
    if scanned_records:
        issues.extend(scan_bytes("".join(scanned_records).encode("utf-8"), "<git-commit-metadata>"))

    diff = subprocess.run(
        ["git", "log", "HEAD", "-p", "--", ".", ":(exclude)*.png", ":(exclude)*.gif"],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout
    diff_lines = [
        ln
        for ln in diff.decode("utf-8", errors="replace").splitlines()
        if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---"))
    ]
    diff_text = "\n".join(diff_lines)
    issues.extend(scan_bytes(diff_text.encode("utf-8"), "<git-history-diff>"))
    return issues


def scan_repo(root: Path, include_untracked: bool = True, check_git_history: bool = False) -> list[dict[str, str]]:
    """Scan all tracked files, optional untracked files, and optional full git history."""
    issues: list[dict[str, str]] = []
    if (root / ".git").exists():
        cmd = ["git", "ls-files", "-z"]
        if include_untracked:
            cmd.extend(["--cached", "--others", "--exclude-standard"])
        raw = subprocess.run(cmd, cwd=root, capture_output=True, check=True).stdout
        rel_paths = [item.decode("utf-8") for item in raw.split(b"\0") if item]
    else:
        rel_paths = [
            p.relative_to(root).as_posix()
            for p in sorted(root.rglob("*"))
            if p.is_file() and ".git" not in p.parts
        ]

    for rel in rel_paths:
        target = root / rel
        if not target.is_file():
            continue
        if target.stat().st_size > 5 * 1024 * 1024:
            issues.append({"file": rel, "rule": "unexpected-large-file"})
            continue
        issues.extend(scan_bytes(target.read_bytes(), rel))

    if check_git_history:
        issues.extend(scan_git_history(root))
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sanitization gate for mac-remote-mesh")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--tracked-only", action="store_true")
    parser.add_argument("--no-git-history", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    issues = scan_repo(
        root,
        include_untracked=not args.tracked_only,
        check_git_history=not args.no_git_history,
    )
    for issue in issues:
        print(f"{issue['file']}: {issue['rule']}", file=sys.stderr)
    if issues:
        print("Sanitization check failed. Matched literals were not printed.", file=sys.stderr)
        return 1
    print("Sanitization checks passed cleanly (0 personal paths, IPs, metadata, or secrets).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
