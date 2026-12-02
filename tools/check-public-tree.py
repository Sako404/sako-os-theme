#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check a public SAKO OS Theme tree before it is published or packaged.

  tools/check-public-tree.py [TREE] [--rules RULES.toml] [--repo]

TREE defaults to this tree. Generic checks (always):

* the file inventory equals .public-manifest.json (paths and SHA-256), if
  the tree has one;
* no symlinks, no .git, no file above the size limit;
* no secrets (private keys, common token formats), no e-mail address other
  than GitHub noreply or example addresses, no absolute home path other
  than the placeholders /home/user and /home/you;
* images carry no metadata: PNG text/eXIf chunks, JPEG EXIF/XMP segments,
  SVG <metadata>, Inkscape/Sodipodi export paths;
* every relative link in a Markdown file points at a file in the tree.

With --rules (the maintainer's private scrub list) every `scrub` pattern
is applied as well. --repo checks a git checkout of the public repository
(CI, maintainers): its .git directory is expected and skipped, and so are
files git ignores (they cannot be published by accident). Prints one line per finding; exit 1 if any.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import sys
import tomllib
from pathlib import Path

SKIP_DIRS = {"__pycache__"}
TEXT_SUFFIX = {".py", ".sh", ".md", ".toml", ".qml", ".in", ".json", ".desktop", ".yml", ".yaml", ".txt",
               ".svg", ".license", ".colors", ".conf", ".service", ""}
SECRETS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), "GitHub token"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b"), "GitHub token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS key"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "Slack token"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{32,}\b"), "API key"),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EMAIL_OK = re.compile(r"(@users\.noreply\.github\.com|@example\.(com|org)|@anthropic\.com|\.service)$", re.I)
HOME = re.compile(r"/home/([a-z_][a-z0-9_-]*)")
HOME_OK = {"user", "you"}
MD_LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")
SVG_META = re.compile(r"<metadata|inkscape:export-filename|sodipodi:docname|inkscape:export-xdpi", re.I)


OUTPUT_DIRS = {"build", "dist"}  # created by building in the tree, never part of it


def tree_files(root: Path) -> list[Path]:
    out = []
    for dirpath, dirs, names in os.walk(root, followlinks=False):
        top = Path(dirpath) == root
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not (top and d in OUTPUT_DIRS)]
        for d in dirs:
            if (Path(dirpath) / d).is_symlink():
                out.append((Path(dirpath) / d).relative_to(root))
        for n in names:
            out.append((Path(dirpath) / n).relative_to(root))
    return sorted(out)


def png_problems(data: bytes) -> list[str]:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return []
    found, i = [], 8
    while i + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[i:i + 8])
        if ctype in (b"tEXt", b"iTXt", b"zTXt", b"eXIf"):
            key = data[i + 8:i + 8 + min(length, 40)].split(b"\0")[0].decode("latin-1", "replace")
            found.append(f"PNG {ctype.decode()} chunk ({key})")
        i += 12 + length
    return found


def jpeg_problems(data: bytes) -> list[str]:
    if not data.startswith(b"\xff\xd8"):
        return []
    found, i = [], 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker in (0xD9, 0xDA):
            break
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        seg = data[i + 4:i + 4 + 32]
        if marker == 0xE1 and (seg.startswith(b"Exif") or b"adobe" in seg.lower()):
            found.append("JPEG EXIF/XMP segment")
        if marker == 0xFE:
            found.append("JPEG comment")
        i += 2 + length
    return found


def main(argv: list[str]) -> int:
    rules_path = None
    in_repo = False
    args = []
    it = iter(argv)
    for a in it:
        if a == "--rules":
            rules_path = Path(next(it))
        elif a == "--repo":
            in_repo = True
        else:
            args.append(a)
    root = Path(args[0] if args else Path(__file__).resolve().parents[1]).resolve()
    rules = tomllib.loads(rules_path.read_text(encoding="utf-8")) if rules_path else {}
    limit = rules.get("size_limit", 1_500_000)
    large = set(rules.get("large", []))
    scrub = [(re.compile(r["pattern"], re.I), r["why"], r.get("paths"), r.get("except_paths", []))
             for r in rules.get("scrub", [])]
    problems: list[str] = []
    files = tree_files(root)
    if (root / ".git").exists():
        if not in_repo:
            problems.append(".git: a public tree is exported without git history")
        files = [f for f in files if f.parts[0] != ".git"]
        if in_repo and files:
            import subprocess
            ignored = subprocess.run(["git", "-C", str(root), "check-ignore", "--no-index", "--stdin", "-z"],
                                     input="\0".join(map(str, files)), capture_output=True, text=True).stdout
            files = [f for f in files if str(f) not in set(ignored.split("\0"))]

    manifest_file = root / ".public-manifest.json"
    if manifest_file.is_file():
        man = json.loads(manifest_file.read_text(encoding="utf-8"))
        listed = {f["path"]: f["sha256"] for f in man["files"]}
        present = {str(f) for f in files if str(f) != ".public-manifest.json"}
        for p in sorted(present - set(listed)):
            problems.append(f"{p}: not in .public-manifest.json")
        for p in sorted(set(listed) - present):
            problems.append(f"{p}: in the manifest but missing")
        for p in sorted(present & set(listed)):
            if hashlib.sha256((root / p).read_bytes()).hexdigest() != listed[p]:
                problems.append(f"{p}: content differs from the manifest")

    from fnmatch import fnmatch
    for rel in files:
        f, s = root / rel, str(rel)
        if f.is_symlink():
            problems.append(f"{s}: symlink")
            continue
        if not f.is_file() or s == ".public-manifest.json":
            continue
        data = f.read_bytes()
        if len(data) > limit and s not in large:
            problems.append(f"{s}: {len(data)} bytes, above the limit {limit}")
        for p in png_problems(data) + jpeg_problems(data):
            problems.append(f"{s}: image metadata: {p}")
        if rel.suffix not in TEXT_SUFFIX and not rel.name.startswith("."):
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        lines = text.splitlines()

        def hit(regex, why, allow=None):
            for n, line in enumerate(lines, 1):
                for m in regex.finditer(line):
                    if allow and allow(m):
                        continue
                    problems.append(f"{s}:{n}: {why}: {m.group(0)[:60]}")

        for regex, why in SECRETS:
            hit(regex, why)
        hit(EMAIL, "e-mail address", lambda m: bool(EMAIL_OK.search(m.group(0))))
        hit(HOME, "home path", lambda m: m.group(1) in HOME_OK)
        if rel.suffix == ".svg" or s.endswith(".svg.in"):
            hit(SVG_META, "SVG editor metadata")
        if rel.suffix == ".md":
            for n, line in enumerate(lines, 1):
                for m in MD_LINK.finditer(line):
                    target = m.group(1)
                    if re.match(r"^[a-z]+:", target):
                        continue
                    if not (f.parent / target).resolve().exists():
                        problems.append(f"{s}:{n}: broken link: {target}")
        for regex, why, paths, except_paths in scrub:
            if paths and not any(fnmatch(s, p) for p in paths):
                continue
            if any(fnmatch(s, p) for p in except_paths):
                continue
            hit(regex, why)

    for p in problems:
        print(p)
    print(f"public tree: {'OK' if not problems else str(len(problems)) + ' finding(s)'} ({len(files)} files"
          f"{', with private scrub rules' if scrub else ''})")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
