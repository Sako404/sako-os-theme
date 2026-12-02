#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Licence checks for the source tree (and the exported public tree).

  tools/check-licences.py [ROOT] [--release]

1. Every source file carries an SPDX-License-Identifier, in its first lines
   or in a `<file>.license` sidecar. Documentation (.md) and licence texts
   are exempt; for artwork the entry in assets/LICENSES.toml is the record.
2. Every identifier used has its full text in LICENSES/<id>.txt, and the
   PKGBUILD declares the same set.
3. Every artwork file is in assets/LICENSES.toml (exact path or glob).
4. --release: no file present in the tree has the status `candidate` or
   `pending-owner-decision`, and no document still carries a
   `PENDING-OWNER` marker.

Exit 1 with one line per finding. Standard library only.
"""

from __future__ import annotations

import fnmatch
import os
import re
import sys
import tomllib
from pathlib import Path

SKIP_DIRS = {".git", "build", "dist", "__pycache__", "pkg", "src"}
EXEMPT_SUFFIX = {".md", ".png", ".jpg", ".jpeg", ".webp", ".license"}
EXEMPT_NAMES = {"LICENSE", ".public-manifest.json"}
ARTWORK = re.compile(r"\.(svg|svg\.in|png|jpg|jpeg|webp)$")
_ID = r"[A-Za-z0-9.+-]*[A-Za-z0-9+]"
SPDX = re.compile(rf"SPDX-License-Identifier:\s*({_ID}(?:\s+(?:OR|AND|WITH)\s+{_ID})*)")


def files(root: Path) -> list[Path]:
    out = []
    for dirpath, dirs, names in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS
                   and not (rel_dir == Path(".") and d in ("build", "dist"))]
        for n in names:
            out.append((Path(dirpath) / n).relative_to(root))
    return sorted(out)


def spdx_of(root: Path, rel: Path) -> list[str] | None:
    sidecar = root / (str(rel) + ".license")
    for f in (sidecar, root / rel):
        if not f.is_file():
            continue
        try:
            head = f.read_bytes()[:4096].decode("utf-8", "replace")
        except OSError:
            continue
        m = SPDX.search(head)
        if m:
            return re.split(r"\s+(?:OR|AND|WITH)\s+", m.group(1))
    return None


def main(argv: list[str]) -> int:
    release = "--release" in argv
    args = [a for a in argv if not a.startswith("--")]
    root = Path(args[0] if args else Path(__file__).resolve().parents[1]).resolve()
    problems: list[str] = []
    all_files = files(root)
    used: set[str] = set()

    register = tomllib.loads((root / "assets/LICENSES.toml").read_text(encoding="utf-8"))["asset"]

    def entry(rel: str):
        exact = [a for a in register if a["path"] == rel]
        if exact:
            return exact[0]
        globs = [a for a in register if fnmatch.fnmatch(rel, a["path"])]
        return globs[0] if globs else None

    for rel in all_files:
        s = str(rel)
        if rel.parts[0] == "LICENSES" or rel.name in EXEMPT_NAMES:
            continue
        if ARTWORK.search(s):
            e = entry(s)
            if e is None:
                problems.append(f"{s}: artwork without an entry in assets/LICENSES.toml")
            else:
                used.add(e["licence"])
                if release and e.get("status") in ("candidate", "pending-owner-decision"):
                    problems.append(f"{s}: artwork status '{e['status']}' (needs the owner's approval)")
            continue
        if rel.suffix in EXEMPT_SUFFIX:
            if release and rel.suffix == ".md" and "PENDING-OWNER" in (root / rel).read_text(encoding="utf-8",
                                                                                          errors="replace"):
                problems.append(f"{s}: still marked PENDING-OWNER")
            continue
        ids = spdx_of(root, rel)
        if ids is None:
            problems.append(f"{s}: no SPDX-License-Identifier (header or {rel.name}.license)")
            continue
        used.update(ids)

    for lic in sorted(used):
        if not (root / "LICENSES" / f"{lic}.txt").is_file():
            problems.append(f"LICENSES/{lic}.txt missing (used by the tree)")
    pkgbuild = root / "packaging/arch/PKGBUILD"
    if pkgbuild.is_file():
        m = re.search(r"^license=\(([^)]*)\)", pkgbuild.read_text(encoding="utf-8"), re.M)
        declared = set(re.findall(r"'([^']+)'", m.group(1))) if m else set()
        if declared != used:
            problems.append(f"PKGBUILD license={sorted(declared)} but the tree uses {sorted(used)}")

    for p in problems:
        print(p)
    if not problems:
        print(f"licences: OK ({len(all_files)} files, {', '.join(sorted(used))})")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
