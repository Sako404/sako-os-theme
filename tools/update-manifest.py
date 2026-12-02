#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rewrite .public-manifest.json from the files git tracks or would track
(untracked files that .gitignore does not exclude).

  tools/update-manifest.py

Run it after adding, removing or changing files, before committing: CI
(tools/check-public-tree.py --repo) fails when the tracked files and the
manifest differ, and tools/make-dist.sh builds the release archive from
the manifest. source_date_epoch (the mtime of every file in the archive)
is the committer date of HEAD, so the same tree gives the same archive.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ".public-manifest.json"


def main() -> int:
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], check=True,
                             capture_output=True, text=True).stdout.split("\0")
    files = []
    for rel in sorted({p for p in tracked if p and p != MANIFEST}):
        path = ROOT / rel
        if not path.is_file():  # deleted in the working tree
            continue
        if path.is_symlink():
            print(f"refusing: {rel} is a symlink", file=sys.stderr)
            return 1
        mode = 0o755 if os.access(path, os.X_OK) else 0o644
        files.append({"path": rel, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "mode": oct(mode)})
    epoch = int(subprocess.run(["git", "-C", str(ROOT), "show", "-s", "--format=%ct", "HEAD"], check=True,
                               capture_output=True, text=True).stdout.strip())
    (ROOT / MANIFEST).write_text(json.dumps({"format": 1, "source_date_epoch": epoch, "files": files}, indent=1)
                                 + "\n", encoding="utf-8")
    print(f"{MANIFEST}: {len(files)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
