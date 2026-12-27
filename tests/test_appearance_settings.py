"""Darstellung in Kartograph: Rohwerte in ``KartographSettings``, bw-guis Abschnitt „Darstellung“, Anwendung.

Felder, Auswahl, Standards und Grenzen kommen aus bw-gui; der Kern hält nur Rohwerte.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from bw_gui.dialogs import (
    APPEARANCE_KEYS,
    REMEMBER_WINDOW_GEOMETRY_KEY,
    TEXT_FONT_FAMILY_KEY,
    TEXT_FONT_SIZE_KEY,
    THEME_KEY,
    appearance_settings_section,
)
from kartograph.adapters.gui._mixin_appearance import WINDOW_GEOMETRY_KEY, AppearanceMixin
from kartograph.core.domain.settings import KartographSettings
from kartograph.core.intents.view_intents import UpdateSettingsIntent


def test_appearance_defaults_to_not_set_and_round_trips():
    assert (KartographSettings().theme, KartographSettings().appearance) == (None, {})
    appearance = {TEXT_FONT_SIZE_KEY: 12, WINDOW_GEOMETRY_KEY: "800x600+0+0"}
    settings = KartographSettings(theme="porcelain", appearance=appearance)
    assert KartographSettings.from_dict(settings.to_dict()) == settings


def test_only_json_scalars_are_kept():
    settings = KartographSettings.from_dict({"appearance": {"a": [1], "b": {"x": 1}, 3: "c", "ok": True}})
    assert settings.appearance == {"ok": True}
    assert KartographSettings.from_dict({"appearance": "kaputt"}).appearance == {}


def test_old_top_level_font_moves_into_appearance_once():
    settings = KartographSettings.from_dict({"text_font_family": " Arial ", "text_font_size": 14})
    assert settings.appearance == {TEXT_FONT_FAMILY_KEY: "Arial", TEXT_FONT_SIZE_KEY: 14}
    assert "text_font_family" not in settings.to_dict()  # never written at the top again
    newer = KartographSettings.from_dict({"text_font_size": 14, "appearance": {TEXT_FONT_SIZE_KEY: 11}})
    assert newer.appearance == {TEXT_FONT_SIZE_KEY: 11}  # the newer value wins
    assert KartographSettings.from_dict({"text_font_size": True}).appearance == {}


class _Controller:
    def __init__(self, settings: KartographSettings) -> None:
        self.state = SimpleNamespace(settings=settings)
        self.dispatched: list = []

    def dispatch(self, intent) -> None:
        self.dispatched.append(intent)
        self.state = SimpleNamespace(settings=intent.settings)


class _Memory:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def restore(self) -> None:
        self.calls.append("restore")

    def flush(self) -> None:
        self.calls.append("flush")


class _Window(AppearanceMixin):
    """The mixin on a stand-in window: recording ``apply_appearance_settings`` and ``geometry_memory``."""

    def __init__(self, settings: KartographSettings, embedded: bool) -> None:
        self._controller = _Controller(settings)
        self.is_embedded = embedded
        self.theme_key = "porcelain"
        self.applied: list[dict] = []
        self.memory_args: dict | None = None

    def apply_appearance_settings(self, raw):
        self.applied.append(dict(raw))

    def geometry_memory(self, *, load, save, enabled):
        if self.is_embedded:
            return None
        self.memory_args = {"load": load, "save": save, "enabled": enabled}
        return _Memory()


def _window(settings: KartographSettings = KartographSettings(), *, embedded: bool = False) -> _Window:
    return _Window(settings, embedded)


def test_alone_the_section_is_bw_guis_with_the_window_theme():
    window = _window(KartographSettings(appearance={TEXT_FONT_SIZE_KEY: 13}))
    (section,) = window._appearance_sections()
    assert section == appearance_settings_section(embedded=False)
    values = window._appearance_dialog_values()
    assert set(values) == set(APPEARANCE_KEYS)
    assert (values[THEME_KEY], values[TEXT_FONT_SIZE_KEY]) == ("porcelain", 13)


def test_embedded_there_is_no_appearance_section():
    assert _window(embedded=True)._appearance_sections() == ()  # it belongs to the whole window


@pytest.mark.parametrize("embedded", [False, True])
def test_a_commit_without_appearance_fields_keeps_everything(embedded):
    window = _window(KartographSettings(appearance={TEXT_FONT_SIZE_KEY: 12}), embedded=embedded)
    window._commit_appearance({"canvas_radius": 1})  # embedded the dialog has no appearance fields
    assert window._controller.dispatched == []


def test_commit_changes_only_appearance_and_never_stores_the_theme():
    window = _window(KartographSettings(canvas_radius=7, theme="mono_day"))
    window._commit_appearance({TEXT_FONT_SIZE_KEY: 13, THEME_KEY: "porcelain", "canvas_radius": 1})
    (intent,) = window._controller.dispatched
    assert isinstance(intent, UpdateSettingsIntent)
    assert intent.settings.appearance == {TEXT_FONT_SIZE_KEY: 13}
    assert (intent.settings.canvas_radius, intent.settings.theme) == (7, "mono_day")  # apply_theme stores the theme


def test_switching_remember_off_forgets_the_geometry():
    window = _window(KartographSettings(appearance={WINDOW_GEOMETRY_KEY: "800x600+0+0"}))
    window._commit_appearance({REMEMBER_WINDOW_GEOMETRY_KEY: False})
    assert window._controller.state.settings.appearance == {REMEMBER_WINDOW_GEOMETRY_KEY: False}


def test_sync_applies_only_on_change_and_ignores_the_geometry():
    window = _window()
    window._sync_appearance(KartographSettings())  # first time: applies (defaults)
    window._sync_appearance(KartographSettings(appearance={WINDOW_GEOMETRY_KEY: "800x600+0+0"}))  # geometry only
    window._sync_appearance(KartographSettings(appearance={TEXT_FONT_SIZE_KEY: 14}))
    assert window.applied == [{}, {TEXT_FONT_SIZE_KEY: 14}]


def test_window_geometry_round_trip_alone():
    window = _window()
    window._restore_window_geometry()
    window._flush_window_geometry()
    assert window._window_geometry_memory.calls == ["restore", "flush"]
    args = window.memory_args
    assert args["enabled"]() is False  # bw-gui default: do not remember
    window._commit_appearance({REMEMBER_WINDOW_GEOMETRY_KEY: True})
    assert args["enabled"]() is True  # read fresh from the AppState each time
    args["save"]("900x700+10+10")
    assert args["load"]() == "900x700+10+10"
    args["save"](None)
    assert WINDOW_GEOMETRY_KEY not in window._controller.state.settings.appearance


def test_embedded_window_geometry_is_the_hosts():
    window = _window(embedded=True)
    window._restore_window_geometry()
    window._flush_window_geometry()  # nothing to flush, no error
    assert window._window_geometry_memory is None
