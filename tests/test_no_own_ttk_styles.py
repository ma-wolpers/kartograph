"""Guard: Kartograph never configures ttk styles itself; bw-gui owns them.

In the Schulpilot window every module shares one Tk interpreter, so a style Kartograph
configured (``TButton``, ``Treeview``, ``Panel.TFrame`` …) would recolour every other
module too (bw-gui ``MODULE_HOST_CONTRACT.md``, invariant 5). Styles are only reachable
through a ``Style`` object; Kartograph creates none and never switches the ttk theme.
Frames pick bw-gui surfaces by name (``Toolbar.TFrame``, ``Panel.TFrame``) instead.
``ParagraphStyle``/``TableStyle`` of the PDF export are different names and allowed.
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "kartograph"


def _offences(path: Path) -> list[str]:
    """``Style(...)`` constructions and ``.theme_use(...)`` calls in *path*."""
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name in {"Style", "theme_use"}:
            found.append(f"{path.relative_to(PACKAGE.parent)}:{node.lineno} {name}(...)")
    return found


def test_kartograph_configures_no_ttk_styles():
    offences = [offence for path in sorted(PACKAGE.rglob("*.py")) for offence in _offences(path)]
    assert not offences, "ttk-Stile gehören bw-gui:\n" + "\n".join(offences)
