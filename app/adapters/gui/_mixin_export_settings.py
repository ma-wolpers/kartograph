"""Export-Einstellungen für das Kartograph-Hauptfenster (Einstellung „Export“).

bw-gui liefert die beiden Felder fertig (``bw_gui.dialogs.export_settings``,
bw-gui-Entscheidung 48): „PDFs nach dem Export automatisch öffnen“ (Standard an)
und „Gesperrte Zieldatei“ (Standard „Fehler melden“, Entscheidung 46).
``KartographSettings`` hält nur Rohwerte (``None`` = nicht gesetzt). Dieses Mixin
übersetzt zwischen beiden:

* Dialog: eigene Sektion „Export“ neben „Anzeige“; das Dialogergebnis wird
  normalisiert gespeichert (``_export_settings_from_payload``),
* Anwendung: ``apply_export_settings`` tauscht den Schnappschuss, den jeder Export
  einmal zu Beginn liest; ``_sync_export_settings`` läuft beim Start und nach jedem
  Dispatch (``apply_state``), mit Merker, damit nur echte Änderungen ihn tauschen.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.core.domain.settings import KartographSettings
from bw_libs.shared_gui_core import ensure_bw_gui_on_path

ensure_bw_gui_on_path()
from bw_gui.dialogs import SettingsSectionSpec as SharedSettingsSectionSpec  # noqa: E402
from bw_gui.dialogs.export_settings import (  # noqa: E402
    LOCKED_TARGET_POLICY_KEY,
    OPEN_AFTER_EXPORT_KEY,
    apply_export_settings,
    export_settings_fields,
    normalize_export_settings,
)

_NOT_APPLIED = object()


class ExportSettingsMixin:
    """Mixin: Export-Einstellungen im Einstellungsdialog und zur Laufzeit."""

    _applied_export_settings: object = _NOT_APPLIED

    @staticmethod
    def _export_settings_raw(settings: KartographSettings) -> dict[str, object]:
        """Rohwerte aus den Einstellungen unter den bw-gui-Schlüsseln."""
        return {
            OPEN_AFTER_EXPORT_KEY: settings.export_open_after,
            LOCKED_TARGET_POLICY_KEY: settings.export_locked_target_policy,
        }

    def _export_settings_section(self) -> SharedSettingsSectionSpec:
        """Sektion „Export“ des Einstellungsdialogs mit den bw-gui-Exportfeldern."""
        return SharedSettingsSectionSpec(key="export", label="Export", fields=export_settings_fields())

    def _export_settings_dialog_values(self) -> dict[str, object]:
        """Gespeicherte Export-Einstellungen, normalisiert als ``initial_values`` für den Dialog."""
        return normalize_export_settings(self._export_settings_raw(self._controller.state.settings))

    @staticmethod
    def _export_settings_from_payload(payload: Mapping[str, object]) -> dict[str, object]:
        """Die Export-Werte aus dem Dialogergebnis als Felder von ``KartographSettings``.

        Args:
            payload: Ergebnis des Einstellungsdialogs.

        Returns:
            ``{"export_open_after": bool, "export_locked_target_policy": str}``
            (normalisiert; Unbekanntes wird zum bw-gui-Standard).
        """
        normalized = normalize_export_settings(
            {key: payload.get(key) for key in (OPEN_AFTER_EXPORT_KEY, LOCKED_TARGET_POLICY_KEY)}
        )
        return {
            "export_open_after": bool(normalized[OPEN_AFTER_EXPORT_KEY]),
            "export_locked_target_policy": str(normalized[LOCKED_TARGET_POLICY_KEY]),
        }

    def _sync_export_settings(self, settings: KartographSettings) -> None:
        """Tauscht den Export-Schnappschuss, wenn sich die Einstellungen seit dem letzten Mal geändert haben.

        Aufgerufen aus ``apply_state`` (nach jedem Dispatch) und beim Start.

        Args:
            settings: Aktuelle Einstellungen aus dem AppState.
        """
        raw = (settings.export_open_after, settings.export_locked_target_policy)
        if raw == self._applied_export_settings:
            return
        self._applied_export_settings = raw
        apply_export_settings(self._export_settings_raw(settings))
