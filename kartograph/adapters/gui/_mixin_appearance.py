"""Darstellung für das Kartograph-Hauptfenster: bw-guis Abschnitt „Darstellung“.

Felder, Auswahl, Standards und Grenzen kommen fertig aus bw-gui
(``bw_gui.dialogs.appearance_settings``, ``docs/APPEARANCE_SETTINGS_CONTRACT.md``);
``KartographSettings`` hält nur Rohwerte (``theme`` und ``appearance``). Dieses Mixin
übersetzt zwischen beiden:

* beim Start: ``appearance`` geht an ``BwBaseWindow`` (Skalierung, Farbstärke, Schrift
  und Bewegung wirken vor dem ersten Stil);
* live im Einstellungsdialog (``on_live_apply``) über
  ``BwBaseWindow.apply_appearance_settings``; das Theme läuft dabei über
  ``apply_theme``, das es wie beim Ansicht-Menü per ``UpdateSettingsIntent`` speichert;
* Commit über ``UpdateSettingsIntent`` (``on_commit``; auch Abbrechen nach einer
  Live-Änderung, bw-gui ``TOGGLE_CONTRACT.md``); ``apply_state`` wendet die Werte
  danach über ``_sync_appearance`` an (mit Merker);
* „Fenstergröße merken“ über bw-guis ``geometry_memory``: wiederherstellen beim Start,
  speichern beim Schließen. GRENZE: Kartograph verfolgt Größenänderungen nicht laufend,
  weil jede Speicherung ein Dispatch durch den ganzen AppState wäre; nach einem Absturz
  gilt die Größe vom letzten regulären Schließen.

Eingebettet in ein bw-gui-``ModuleHost``-Fenster gehört all das dem ganzen Fenster
(bw-gui ``MODULE_HOST_CONTRACT.md``, Invariante 5): Der Abschnitt entfällt, und
``BwBaseWindow`` wendet nichts an. Die gespeicherten Werte bleiben.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping

from bw_gui.dialogs import (
    APPEARANCE_KEYS,
    REMEMBER_WINDOW_GEOMETRY_KEY,
    THEME_KEY,
    appearance_settings_section,
    normalize_appearance_settings,
)
from bw_gui.dialogs import SettingsSectionSpec as SharedSettingsSectionSpec

from kartograph.core.domain.settings import KartographSettings
from kartograph.core.intents.view_intents import UpdateSettingsIntent

WINDOW_GEOMETRY_KEY = "window_geometry"
"""Gemerkte Fenstergröße im Rohwert-Objekt ``appearance`` (Inhalt bestimmt bw-gui)."""

_STORED_KEYS = APPEARANCE_KEYS - {THEME_KEY}
"""Was ``appearance`` hält: alles außer dem Theme, das in ``KartographSettings.theme`` liegt."""

_NOT_APPLIED = object()


class AppearanceMixin:
    """Mixin: Abschnitt „Darstellung“ im Einstellungsdialog und zur Laufzeit."""

    _applied_appearance: object = _NOT_APPLIED
    _window_geometry_memory = None

    def _appearance_sections(self) -> tuple[SharedSettingsSectionSpec, ...]:
        """Abschnitt „Darstellung“ aus bw-gui; eingebettet keiner (er gehört dem Fenster)."""
        section = appearance_settings_section(embedded=self.is_embedded)
        return () if section is None else (section,)

    def _appearance_dialog_values(self) -> dict[str, object]:
        """Gespeicherte Werte, normalisiert, mit dem Theme, das das Fenster gerade zeigt."""
        values = normalize_appearance_settings(self._controller.state.settings.appearance)
        values[THEME_KEY] = self.theme_key
        return values

    def _apply_appearance_live(self, values: Mapping[str, object]) -> None:
        """Wendet die Live-Felder (Theme, Farbstärke, Schrift) sofort an (``on_live_apply``).

        Das Theme speichert ``apply_theme`` (wie beim Ansicht-Menü); der Rest ändert den
        AppState erst im Commit. Der Merker bleibt unverändert, damit der folgende Commit
        die Wahl in jedem Fall als neuen Stand anwendet.
        """
        self.apply_appearance_settings(values)

    def _commit_appearance(self, values: Mapping[str, object]) -> None:
        """Speichert die Darstellung über ``UpdateSettingsIntent`` (``on_commit``); nur ``appearance`` ändert sich.

        ``apply_state`` wendet sie danach über ``_sync_appearance`` an. Ohne
        Darstellungs-Felder in *values* (eingebettet fehlt der Abschnitt, bw-gui ruft
        ``on_commit`` aber bei jedem Anwenden) bleibt alles Gespeicherte. Wer
        „Fenstergröße merken“ abschaltet, verliert die gemerkte Größe.
        """
        taken = {key: values[key] for key in _STORED_KEYS if key in values}
        if not taken:
            return
        settings = self._controller.state.settings
        stored = {**settings.appearance, **taken}
        if not normalize_appearance_settings(stored)[REMEMBER_WINDOW_GEOMETRY_KEY]:
            stored.pop(WINDOW_GEOMETRY_KEY, None)
        if stored != settings.appearance:
            self._controller.dispatch(UpdateSettingsIntent(settings=dataclasses.replace(settings, appearance=stored)))

    def _sync_appearance(self, settings: KartographSettings) -> None:
        """Wendet die gespeicherte Darstellung an, wenn sie sich seit dem letzten Mal geändert hat.

        Aufgerufen aus ``apply_state`` (nach jedem Dispatch) und beim Start. Die gemerkte
        Fenstergröße zählt nicht als Änderung. Das Theme wendet ``apply_state`` selbst an.

        Args:
            settings: Aktuelle Einstellungen aus dem AppState.
        """
        current = {key: value for key, value in settings.appearance.items() if key != WINDOW_GEOMETRY_KEY}
        if current == self._applied_appearance:
            return
        self._applied_appearance = current
        self.apply_appearance_settings(current)  # no theme key: the theme stays as it is

    def _restore_window_geometry(self) -> None:
        """Gemerkte Fenstergröße wiederherstellen (allein; eingebettet ist ``geometry_memory`` ``None``)."""
        self._window_geometry_memory = self.geometry_memory(
            load=lambda: self._controller.state.settings.appearance.get(WINDOW_GEOMETRY_KEY),
            save=self._save_window_geometry,
            enabled=lambda: bool(
                normalize_appearance_settings(self._controller.state.settings.appearance)[REMEMBER_WINDOW_GEOMETRY_KEY]
            ),
        )
        if self._window_geometry_memory is not None:
            self._window_geometry_memory.restore()

    def _flush_window_geometry(self) -> None:
        """Beim Schließen: die aktuelle Fenstergröße speichern (falls gemerkt)."""
        if self._window_geometry_memory is not None:
            self._window_geometry_memory.flush()

    def _save_window_geometry(self, geometry: str | None) -> None:
        """``save`` der Fenstergrößen-Erinnerung: Wert setzen oder (``None``) vergessen, per Intent."""
        settings = self._controller.state.settings
        stored = dict(settings.appearance)
        if geometry is None:
            stored.pop(WINDOW_GEOMETRY_KEY, None)
        else:
            stored[WINDOW_GEOMETRY_KEY] = geometry
        self._controller.dispatch(UpdateSettingsIntent(settings=dataclasses.replace(settings, appearance=stored)))
