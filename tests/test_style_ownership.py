"""Kartograph changes no bw-gui style when its theme is applied, standalone either.

bw-gui owns its styles in every program (bw-gui ``THEME_CONTRACT.md``, "Style
ownership"). ``tests/test_no_own_ttk_styles.py`` already forbids ``Style(...)`` in the
source; this test checks the running window: the real ``apply_theme`` path (bw-gui's
shell plus ``_apply_kartograph_theme`` for the classic Tk widgets) must leave every
bw-gui style exactly as bw-gui configured it. Isolated workspace, synthetic plan only.
"""

from __future__ import annotations

import pytest
from bw_gui.testing.window_state import bw_gui_style_overrides

from kartograph.tools.isolated_window import open_isolated_window
from kartograph.tools.perf_bench_docs_table import build_synthetic_plan


@pytest.fixture
def window(tmp_path):
    """Main window on a small synthetic plan in an isolated workspace."""
    app, close = open_isolated_window(tmp_path, build_synthetic_plan(2, 2, 1))
    app.tk_root.update()
    yield app
    close()


@pytest.mark.parametrize("theme_key", ["mono_day", "mono_night"])
def test_kartograph_theme_changes_no_bw_gui_style(window, theme_key):
    """``apply_theme`` (shell + Kartograph hook) reports no changed bw-gui style."""

    def apply_theme(_root, key):
        window.apply_theme(key)

    assert bw_gui_style_overrides(window.tk_root, apply_theme, theme_key) == []
