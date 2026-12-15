"""Der eine Weg, auf dem Kartograph eine Exportdatei schreibt: ``bw_gui.files.ExportService``.

Jeder Export (Plan-PDF, Gruppen-PDF, Namenfit-CSV, PNG-ZIP) übergibt hier nur
einen *Writer*, der die fertige Datei an den Pfad schreibt, den er bekommt. Der
Dienst

* prüft **vor** dem Rendern, ob die Zieldatei in einem anderen Programm geöffnet
  ist; nach der Einstellung „Gesperrte Zieldatei“ bricht er ab („Fehler melden“,
  Standard) oder schreibt „Name (neu)“ (bw-gui-Entscheidungen 44/46),
* schreibt in eine versteckte Hilfsdatei neben dem Ziel und ersetzt das Ziel erst
  danach (nie eine halbe Datei),
* öffnet ein PDF danach, wenn „PDFs nach dem Export automatisch öffnen“ an ist.

Erwartete Fehler (Sperre, Schreibschutz, Datenträger) stehen im ``ExportResult``;
Programmierfehler eines Writers werden durchgereicht.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from bw_gui.files import Container, ExportResult, ExportService, OnExisting

EXPORT_KINDS = ("pdf", "csv", "png")
"""Inhaltsarten, die Kartograph exportiert (``configure_app`` in der Composition-Root)."""


def export_through_service(
    kind: str,
    target: Path,
    writer: Callable[[Path], None],
    *,
    container: Container = Container.FILE,
    service: ExportService | None = None,
) -> ExportResult:
    """Schreibt eine Exportdatei über den Export-Dienst.

    Der Dateidialog hat vor dem Überschreiben schon gefragt, deshalb ersetzt der
    Dienst ein vorhandenes Ziel (``OnExisting.REPLACE``), atomar.

    Args:
        kind: ``"pdf"``, ``"csv"`` oder ``"png"`` (aus :data:`EXPORT_KINDS`).
        target: Die gewählte Zieldatei.
        writer: Schreibt die vollständige Datei an den übergebenen Pfad.
        container: ``Container.ZIP`` für ein ZIP mit *kind*-Inhalt.
        service: Export-Dienst; ``None`` nimmt den der konfigurierten App (Tests
            übergeben einen mit eigener Sperrprüfung).

    Returns:
        Ergebnis mit dem tatsächlich geschriebenen Pfad oder dem Fehler.
    """
    exporter = service or ExportService()
    return exporter.export_file(kind, Path(target), writer, on_existing=OnExisting.REPLACE, container=container)
