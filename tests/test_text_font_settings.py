"""Textfeld-Schrift in Kartograph: Rohwerte in ``KartographSettings``, Einstellung „Anzeige“, Anwendung.

Auswahl, Standard und Grenzen kommen aus bw-gui; der Kern hält nur Rohwerte (``None`` = nicht gesetzt).
"""

from __future__ import annotations

from types import SimpleNamespace

from kartograph.adapters.gui import _mixin_text_font as text_font_module
from kartograph.adapters.gui._mixin_text_font import TextFontMixin
from kartograph.core.domain.settings import KartographSettings
from kartograph.core.intents.view_intents import UpdateSettingsIntent
from bw_gui.dialogs import TEXT_FONT_FAMILY_KEY, TEXT_FONT_SIZE_KEY, text_font_settings_fields
from bw_gui.theming import DEFAULT_TEXT_FONT_FAMILY, DEFAULT_TEXT_FONT_SIZE


def test_font_defaults_to_not_set_and_round_trips():
    assert (KartographSettings().text_font_family, KartographSettings().text_font_size) == (None, None)
    settings = KartographSettings(text_font_family="Arial", text_font_size=12)
    assert KartographSettings.from_dict(settings.to_dict()) == settings


def test_wrong_types_become_not_set():
    settings = KartographSettings.from_dict({"text_font_family": 3, "text_font_size": True})
    assert (settings.text_font_family, settings.text_font_size) == (None, None)
    assert KartographSettings.from_dict({"text_font_family": "  "}).text_font_family is None


class _Controller:
    def __init__(self, settings: KartographSettings) -> None:
        self.state = SimpleNamespace(settings=settings)
        self.dispatched: list = []

    def dispatch(self, intent) -> None:
        self.dispatched.append(intent)
        self.state = SimpleNamespace(settings=intent.settings)


def _window(settings: KartographSettings = KartographSettings()) -> TextFontMixin:
    window = TextFontMixin()
    window._controller = _Controller(settings)
    window.tk_root = SimpleNamespace()
    return window


def test_display_section_and_normalized_dialog_values():
    window = _window()
    section = window._text_font_settings_section()
    assert (section.key, section.label, section.fields) == ("display", "Anzeige", text_font_settings_fields())
    assert window._text_font_dialog_values() == {
        TEXT_FONT_FAMILY_KEY: DEFAULT_TEXT_FONT_FAMILY,
        TEXT_FONT_SIZE_KEY: DEFAULT_TEXT_FONT_SIZE,
    }


def test_commit_changes_only_the_font_fields():
    window = _window(KartographSettings(canvas_radius=7))
    window._commit_text_font({TEXT_FONT_FAMILY_KEY: "segoe ui", TEXT_FONT_SIZE_KEY: 13, "canvas_radius": 1})
    (intent,) = window._controller.dispatched
    assert isinstance(intent, UpdateSettingsIntent)
    assert (intent.settings.text_font_family, intent.settings.text_font_size) == ("Segoe UI", 13)
    assert intent.settings.canvas_radius == 7


def test_sync_applies_only_on_change(monkeypatch):
    applied: list[dict] = []
    monkeypatch.setattr(text_font_module, "apply_text_font_settings", lambda _root, raw: applied.append(dict(raw)))
    window = _window()
    window._sync_text_font(KartographSettings())  # first time: applies (defaults)
    window._sync_text_font(KartographSettings())  # unchanged: nothing
    window._sync_text_font(KartographSettings(text_font_family="Arial", text_font_size=14))
    assert applied == [
        {TEXT_FONT_FAMILY_KEY: None, TEXT_FONT_SIZE_KEY: None},
        {TEXT_FONT_FAMILY_KEY: "Arial", TEXT_FONT_SIZE_KEY: 14},
    ]
