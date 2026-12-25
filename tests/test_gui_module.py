"""``kartograph.gui_module``: Kartograph builds as a module of a bw-gui ``ModuleHost`` (Schulpilot Stufe 1).

Synthetic workspace only (``tmp_path``: empty ``plans/``, a settings file with an own
theme); ``APPDATA`` points into ``tmp_path`` as well, so backups and data folders never
touch real data. Checks the embedding rules of bw-gui's contract: the host owns
title, icon, placement and the one theme; Kartograph's stored theme neither switches
the host nor gets overwritten by the host's theme.
"""

from __future__ import annotations

import pytest

from bw_gui.files import atomic_write_json, ensure_dir, read_json
from bw_gui.hosting import ModuleHost
from bw_gui.runtime import widgets
from bw_gui.runtime._module_slot import SLOT_BUILT
from bw_gui.testing.tk_root import create_tk_root, default_root

from kartograph.core.intents import OpenSettingsIntent
from kartograph.gui_module import build_window

# A known own theme, and a legacy/unknown key: Settings stores it raw, the window normalizes it.
OWN_THEMES = ("sand_terracotta", "no_such_theme")
# Not bw-gui's default theme: a wrong fallback (unknown key -> default) would switch the host visibly.
HOST_THEME = "mono_night"


@pytest.mark.parametrize("own_theme", OWN_THEMES)
def test_kartograph_builds_into_a_module_host_and_keeps_the_hosts_theme(tmp_path, monkeypatch, own_theme):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    workspace = tmp_path / "workspace"
    plans = ensure_dir(workspace / "plans")
    settings_path = workspace / "config" / "kartograph_settings.json"
    atomic_write_json(settings_path, {"plans_dir": str(plans), "theme": own_theme})

    host = create_tk_root(lambda: ModuleHost(start_maximized=False, theme_key=HOST_THEME))
    # Tk images/fonts/variables without ``master`` use the process's default root; other Tk tests
    # of this suite may have created one first. In Schulpilot the host is the only root.
    with default_root(host.tk_root):
        try:
            host.add_module("kartograph", "Kartograph", lambda: build_window(workspace))
            window = host.show("kartograph")
            host.tk_root.update()  # deferred start view and the first apply_state
            assert host.slots["kartograph"].state == SLOT_BUILT
            assert window.tk_root is host.tk_root
            assert host.tk_root.title() == "Schulpilot – Kartograph"
            assert host.theme_key == HOST_THEME == window.theme_key  # the stored own theme did not switch the host
            window._controller.dispatch(OpenSettingsIntent())  # reloads the file, as "Einstellungen" does
            host.tk_root.update()  # apply_state ran: an unchanged setting must not switch the host either
            assert host.theme_key == HOST_THEME
            sections = [section.key for section in window._build_settings_dialog_spec().sections]
            assert "display" not in sections  # the text font belongs to the whole window (invariant 5)

            window.toggle_theme()  # embedded: switches the host's one theme ...
            host.tk_root.update()
            assert host.theme_key != HOST_THEME and window.theme_key == host.theme_key
            assert read_json(settings_path).get("theme") == own_theme  # ... but never stores it as Kartograph's own
        finally:
            host.tk_root.destroy()


# Style names every module of a Schulpilot window shares: bw-gui's base styles and surfaces.
SHARED_STYLES = ("TFrame", "TLabel", "TButton", "TEntry", "Treeview", "Treeview.Heading", "Panel.TFrame",
                 "Toolbar.TFrame")


def _shared_style_snapshot(style) -> dict[str, object]:
    """Options and state maps of the shared styles plus the ttk theme in use.

    Compared in Tcl's string form: Python's view of one and the same value may be ``1``
    or ``[1]`` depending on how Tcl last represented it.
    """
    snapshot: dict[str, object] = {"theme": style.theme_use()}
    for name in SHARED_STYLES:
        snapshot[name] = tuple(style.tk.eval(f"ttk::style {command} {name}") for command in ("configure", "map"))
    return snapshot


def test_building_kartograph_leaves_the_shared_ttk_styles_alone(tmp_path, monkeypatch):
    """All modules share one Tk interpreter: Kartograph must not restyle bw-gui's names.

    It used to configure ``TFrame``/``TLabel``/``TButton``/``TEntry``/``Treeview`` and
    ``Panel.TFrame`` with its own values; in the Schulpilot window that recoloured
    Kursplaner (bluish surfaces, dark text on the selected row, taller buttons).
    """
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    workspace = tmp_path / "workspace"
    plans = ensure_dir(workspace / "plans")
    atomic_write_json(workspace / "config" / "kartograph_settings.json", {"plans_dir": str(plans)})

    host = create_tk_root(lambda: ModuleHost(start_maximized=False, theme_key=HOST_THEME))
    with default_root(host.tk_root):
        try:
            style = widgets.Style(host.tk_root)
            before = _shared_style_snapshot(style)
            host.add_module("kartograph", "Kartograph", lambda: build_window(workspace))
            host.show("kartograph")
            host.tk_root.update()  # deferred start view and the first apply_state
            assert _shared_style_snapshot(style) == before
        finally:
            host.tk_root.destroy()
