"""Remove web-app files that were unzipped into the Python package by mistake.

bregma-web.zip contains a top-level folder called `bregma`, so unzipping it
inside the desktop repository merges it into `bregma/`, the Python package,
instead of creating a separate folder. This removes those files and leaves
the package itself untouched.

Run it from the repository root:

    python fix_repo_layout.py            # show what would go
    python fix_repo_layout.py --delete   # actually remove them
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

# Everything the web zip puts in place. The Python modules are never listed.
WEB_FILES = [
    "index.html", "style.css", "app.js", "coords.js", "sites.js", "sw.js",
    "manifest.webmanifest", "icon.svg", "icon-192.png", "icon-512.png",
    "CARD.html", "README.md", ".gitignore",
]
WEB_DIRS = ["tests"]

KEEP = {"__init__.py", "__main__.py", "app.py", "atlas_io.py", "store.py",
        "transform.py"}


def main(argv: list[str]) -> int:
    pkg = Path("bregma")
    if not (pkg / "app.py").exists():
        print("  Run this from the Bregma repository root "
              "(the folder containing bregma/app.py).")
        return 1

    doomed: list[Path] = []
    for name in WEB_FILES:
        p = pkg / name
        if p.is_file():
            doomed.append(p)
    for name in WEB_DIRS:
        p = pkg / name
        # the package has no tests folder of its own; the repo's is at the root
        if p.is_dir():
            doomed.append(p)

    if not doomed:
        print("  Nothing to clean: the package holds no web files.")
        return 0

    for p in doomed:
        print(f"  {'dir ' if p.is_dir() else 'file'}  {p.as_posix()}")

    if "--delete" not in argv:
        print(f"\n  {len(doomed)} item(s) would be removed. "
              "Re-run with --delete to do it.")
        return 0

    for p in doomed:
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
    print(f"\n  Removed {len(doomed)} item(s).")

    left = sorted(q.name for q in pkg.iterdir() if q.is_file())
    print(f"  bregma/ now holds: {', '.join(left)}")
    missing = KEEP - set(left)
    if missing:
        print(f"  WARNING: these should be here and are not: {sorted(missing)}")
        return 1
    print("  Commit the deletions in GitHub Desktop.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
