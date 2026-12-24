"""Rückmeldung nach einem Export, gleich für alle Kartograph-Exporte.

Texte für Fehler, „unter anderem Namen gespeichert“ und ein gescheitertes
Öffnen kommen aus ``bw_gui.dialogs.export_feedback``, damit jedes Programm sie
gleich formuliert. Hier wird nur entschieden, *wie* Kartograph sie zeigt:

* Fehler: Fehlermeldung, der Exportdialog bleibt offen.
* Erfolg: Statuszeile. Wurde die Datei unter einem anderen Namen gespeichert
  (Einstellung „Gesperrte Zieldatei“ = „Als ‚Name (neu)‘ speichern“), sagt das eine
  Meldung, nie nur die Statuszeile (bw-gui-Entscheidung 46: keine stille Abweichung).
* Konnte ein PDF nach dem Export nicht geöffnet werden, warnt eine Meldung; die
  Datei ist trotzdem gespeichert.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from bw_gui.dialogs.export_feedback import export_error_text, post_export_error_text, published_elsewhere_text
from bw_gui.files import ExportResult

from kartograph.adapters.gui.dialog_services import messagebox


def show_export_result(
    result: ExportResult,
    requested: Path,
    *,
    parent,
    failure_title: str,
    success_status: Callable[[Path], str],
    status_var,
) -> bool:
    """Zeigt das Ergebnis eines Exports an.

    Args:
        result: Ergebnis des Export-Dienstes.
        requested: Die im Dateidialog gewählte Zieldatei.
        parent: Elternfenster der Meldungen (der Exportdialog).
        failure_title: Titel der Fehlermeldung, z. B. „PDF-Export fehlgeschlagen“.
        success_status: Statuszeilen-Text aus dem tatsächlich geschriebenen Pfad.
        status_var: Statuszeile des Hauptfensters (``set``).

    Returns:
        ``True``, wenn eine Datei geschrieben wurde (Aufrufer schließt den Dialog);
        ``False`` nach einer Fehlermeldung.
    """
    if not result.artifacts:
        error = result.failures[0].error if result.failures else None
        text = export_error_text(error) if error is not None else "Es wurde nichts exportiert."
        messagebox.showerror(failure_title, text, parent=parent)
        return False
    published = result.artifacts[0].path
    status_var.set(success_status(published))
    elsewhere = published_elsewhere_text(requested, published)
    if elsewhere:
        messagebox.showinfo("Unter anderem Namen gespeichert", elsewhere, parent=parent)
    not_opened = post_export_error_text(result.post_export)
    if not_opened:
        messagebox.showwarning("Nicht geöffnet", not_opened, parent=parent)
    return True
