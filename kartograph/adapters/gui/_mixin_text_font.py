"""Textfeld-Schrift für das Kartograph-Hauptfenster (Einstellung „Anzeige“).

bw-gui gibt allen Textfeldern ohne eigene Schrift (Notizen, Kompetenzformular,
Notizdialoge über ``WrappedTextField``) seinen Named Font ``BwTextFont``. Felder,
Auswahl, Standard und Grenzen kommen fertig aus bw-gui
(``bw_gui.dialogs.text_font_settings``); ``KartographSettings`` hält nur Rohwerte
(``None`` = nicht gesetzt). Dieses Mixin übersetzt zwischen beiden:

* live im Einstellungsdialog (``on_live_apply``, ohne Dispatch),
* Commit über ``UpdateSettingsIntent`` (``on_commit``; auch Abbrechen nach einer
  Live-Änderung, bw-gui ``TOGGLE_CONTRACT.md``),
* Anwendung aus dem AppState in ``apply_state`` und beim Start
  (``_sync_text_font``, mit Merker, damit nicht jeder Dispatch die Schrift neu setzt).

Eingebettet in ein bw-gui-``ModuleHost``-Fenster gehört die Schrift dem ganzen Fenster
(bw-gui ``MODULE_HOST_CONTRACT.md``, Invariante 5): Die Sektion entfällt, und
``BwBaseWindow.apply_text_font_settings`` wendet nichts an. Die gespeicherte Wahl bleibt.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping

from kartograph.core.domain.settings import KartographSettings
from kartograph.core.intents.view_intents import UpdateSettingsIntent
from bw_gui.dialogs import SettingsSectionSpec as SharedSettingsSectionSpec
from bw_gui.dialogs import (
    TEXT_FONT_FAMILY_KEY,
    TEXT_FONT_SIZE_KEY,
    normalize_text_font_settings,
    text_font_settings_fields,
)

_NOT_APPLIED = object()


class TextFontMixin:
    """Mixin: Textfeld-Schrift im Einstellungsdialog und zur Laufzeit."""

    _applied_text_font: object = _NOT_APPLIED

    @staticmethod
    def _text_font_raw(settings: KartographSettings) -> dict[str, object]:
        """Rohwerte aus den Einstellungen unter den bw-gui-Schlüsseln."""
        return {TEXT_FONT_FAMILY_KEY: settings.text_font_family, TEXT_FONT_SIZE_KEY: settings.text_font_size}

    def _text_font_settings_sections(self) -> tuple[SharedSettingsSectionSpec, ...]:
        """Sektion „Anzeige“ mit den bw-gui-Schriftfeldern; eingebettet keine (die Schrift gehört dem Fenster)."""
        if self.is_embedded:
            return ()
        return (SharedSettingsSectionSpec(key="display", label="Anzeige", fields=text_font_settings_fields()),)

    def _text_font_dialog_values(self) -> dict[str, object]:
        """Gespeicherte Schrift, normalisiert als ``initial_values`` für den Dialog."""
        return normalize_text_font_settings(self._text_font_raw(self._controller.state.settings))

    def _apply_text_font_live(self, values: Mapping[str, object]) -> None:
        """Wendet die Schrift aus dem Dialog sofort an (``on_live_apply``); ändert den AppState nicht.

        Textfelder folgen dem Named Font von selbst. Der Merker bleibt unverändert,
        damit der folgende Commit die Wahl in jedem Fall als neuen Stand anwendet.
        """
        self.apply_text_font_settings(values)

    def _commit_text_font(self, values: Mapping[str, object]) -> None:
        """Speichert die Schrift über ``UpdateSettingsIntent`` (``on_commit``); nur die Schriftfelder ändern sich.

        ``apply_state`` wendet sie danach über ``_sync_text_font`` an. Ohne Schriftfelder
        in *values* (eingebettet fehlt die Sektion, bw-gui ruft ``on_commit`` aber bei
        jedem Anwenden) bleibt die gespeicherte Wahl, statt auf den Standard zu fallen.
        """
        if TEXT_FONT_FAMILY_KEY not in values and TEXT_FONT_SIZE_KEY not in values:
            return
        normalized = normalize_text_font_settings(values)
        self._controller.dispatch(UpdateSettingsIntent(settings=dataclasses.replace(
            self._controller.state.settings,
            text_font_family=str(normalized[TEXT_FONT_FAMILY_KEY]),
            text_font_size=int(normalized[TEXT_FONT_SIZE_KEY]),
        )))

    def _sync_text_font(self, settings: KartographSettings) -> None:
        """Wendet die Schrift aus dem AppState an, wenn sie sich seit dem letzten Mal geändert hat.

        Aufgerufen aus ``apply_state`` (nach jedem Dispatch) und beim Start. Der
        Merker vermeidet, dass jeder Dispatch die installierten Schriften abfragt.

        Args:
            settings: Aktuelle Einstellungen aus dem AppState.
        """
        raw = (settings.text_font_family, settings.text_font_size)
        if raw == self._applied_text_font:
            return
        self._applied_text_font = raw
        self.apply_text_font_settings(self._text_font_raw(settings))
