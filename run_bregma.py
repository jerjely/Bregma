"""Entry point for the frozen builds.

PyInstaller runs its entry script as a top-level module, so `bregma/__main__.py`
and its relative import cannot be used for this: the script has no parent
package and the import fails at startup. This file imports absolutely instead.

Running from a conda environment still goes through `python -m bregma`, which
does set the package, so both paths work.
"""

from bregma.app import main

if __name__ == "__main__":
    raise SystemExit(main())
