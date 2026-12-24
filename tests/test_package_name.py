"""The program is the package ``kartograph``, next to the start script ``kartograph.py``.

Since Schulpilot (Stufe 0.4) every app has its own top-level package name, so
several apps can share one process; before, Blattwerk, Korrektor and Kartograph
all used ``app``. The start script ``kartograph.py`` stays (start menu entries
call it); a regular package (with ``__init__.py``) wins over a module of the
same name on the same ``sys.path`` entry, so ``import kartograph`` always finds
the package. ``pyproject.toml`` publishes only this package for ``pip install -e``.
"""

from __future__ import annotations

import importlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_import_kartograph_finds_the_package_not_the_start_script():
    """``kartograph`` resolves to ``kartograph/__init__.py`` although ``kartograph.py`` exists."""
    package = importlib.import_module("kartograph")

    assert Path(package.__file__).resolve() == REPO_ROOT / "kartograph" / "__init__.py"
    assert (REPO_ROOT / "kartograph.py").is_file()
