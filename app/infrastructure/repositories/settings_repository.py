"""JSON-Repository der Programmeinstellungen (``config/kartograph_settings.json``).

Lesen und Schreiben laufen über ``bw_gui.files`` (Prinzip F). Fehlende, kaputte
oder unlesbare Dateien ergeben leere Einstellungen (die Domäne setzt Defaults).
Ein Speicherfehler wird nie verschluckt: Er geht an ``on_save_error``; die
geänderten Einstellungen gelten dann bis zum Programmende, ohne gespeichert zu
sein (Nutzerentscheidung 2026-12-14).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from bw_gui.files import FileServiceError, atomic_write_json, read_json_or_default


class JsonSettingsRepository:
    """Liest und schreibt die Einstellungsdatei (implementiert ``SettingsRepository``)."""

    def __init__(self, config_path: Path, *, on_save_error: Callable[[FileServiceError], None]) -> None:
        """Merkt sich Datei und Fehlerweg.

        Args:
            config_path: Einstellungsdatei.
            on_save_error: Pflicht (keine stille Voreinstellung): erhält jeden
                Fehler beim Speichern; die GUI zeigt ihn an.
        """
        self._config_path = config_path
        self._on_save_error = on_save_error

    def load_settings(self) -> dict:
        """Die gespeicherten Einstellungen; ``{}``, wenn die Datei fehlt, kaputt oder kein Objekt ist."""
        payload = read_json_or_default(self._config_path, {}, tolerate={"missing", "unreadable", "invalid"})
        return payload if isinstance(payload, dict) else {}

    def save_settings(self, payload: dict) -> bool:
        """Schreibt *payload* atomar (UTF-8, ``indent=2``, ohne abschließenden Zeilenumbruch).

        Args:
            payload: Zu speichernde Einstellungen.

        Returns:
            ``True``, wenn gespeichert; ``False``, wenn nicht (der Fehler ist dann
            schon an ``on_save_error`` gegangen).
        """
        try:
            atomic_write_json(self._config_path, payload)
        except FileServiceError as error:
            self._on_save_error(error)
            return False
        return True
