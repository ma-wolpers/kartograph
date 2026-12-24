"""Mixin: Speicher- und Sicherungsfehler der Repositories sichtbar machen.

Ziel der ``ErrorRelay``-Rückrufe aus der Composition-Root (``kartograph.py`` bindet sie):

* **Einstellungen nicht gespeichert** (Nutzerentscheidung 2026-12-14): Fehlermeldung
  mit Datei und Grund, einmal pro Problem (dieselbe Meldung erscheint beim nächsten
  Theme-Wechsel nicht erneut), dazu Statuszeile und Log bei jedem Fehlschlag. Die
  Einstellungen wirken weiter, bis Kartograph beendet wird.
* **Sicherung fehlgeschlagen** (bw-gui-Entscheidung 45): Statuszeile und Log; die
  Plandatei selbst ist gespeichert, deshalb kein Dialog mitten im Arbeiten.
"""

from __future__ import annotations

from bw_gui.files import FileServiceError

from kartograph.adapters.gui.dialog_services import messagebox
from kartograph.adapters.gui.main_window_constants import LOGGER

SETTINGS_NOT_SAVED_TITLE = "Einstellungen nicht gespeichert"
SETTINGS_NOT_SAVED_CONSEQUENCE = (
    "Die Änderungen gelten, bis Kartograph beendet wird, sind aber nicht gespeichert."
)
SETTINGS_NOT_SAVED_STATUS = "Einstellungen nicht gespeichert (siehe Meldung)"


def backup_failed_status(error: FileServiceError) -> str:
    """Statuszeilen-Text für einen fehlgeschlagenen Sicherungs-Snapshot.

    Args:
        error: Fehler aus ``bw_gui.files`` (nennt Datei und Grund).
    """
    return f"Sicherung fehlgeschlagen: {error} Der Plan selbst ist gespeichert."


class SaveErrorsMixin:
    """Mixin: zeigt Fehler beim Speichern der Einstellungen und beim Sichern von Plänen an."""

    _settings_save_failures = 0
    """Zählt fehlgeschlagene Einstellungs-Speicherungen (für die Erfolgsmeldung des Dialogs)."""

    def report_settings_save_error(self, error: FileServiceError) -> None:
        """Meldet einen Speicherfehler der Einstellungen (Statuszeile immer, Dialog einmal pro Problem).

        Args:
            error: Fehler aus ``bw_gui.files`` (nennt Datei und Grund).
        """
        LOGGER.warning("Einstellungen nicht gespeichert: %s", error)
        self._settings_save_failures += 1
        self.status_var.set(SETTINGS_NOT_SAVED_STATUS)
        shown = self.__dict__.setdefault("_shown_settings_errors", set())
        text = str(error)
        if text in shown:
            return
        shown.add(text)
        messagebox.showerror(SETTINGS_NOT_SAVED_TITLE, f"{text}\n\n{SETTINGS_NOT_SAVED_CONSEQUENCE}", parent=self)

    def report_backup_error(self, error: FileServiceError) -> None:
        """Meldet einen fehlgeschlagenen Sicherungs-Snapshot in Statuszeile und Log.

        Args:
            error: Fehler aus ``bw_gui.files`` (nennt Datei und Grund).
        """
        LOGGER.warning("Sicherung fehlgeschlagen: %s", error)
        self.status_var.set(backup_failed_status(error))
