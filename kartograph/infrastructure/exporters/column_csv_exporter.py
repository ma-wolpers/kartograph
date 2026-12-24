"""Schreibt die Spalten-CSV (Name + Wert einer Spalte der Datenansicht) für den Korrektor.

Reine I/O-Schicht: welche Personen mit welchem Namen und Wert in der Datei
stehen, entscheidet ``kartograph/core/domain/column_csv_export.build_column_csv_rows``.
Format: Semikolon, UTF-8 mit BOM, damit Excel in deutscher Einstellung die
Datei mit Umlauten direkt in Spalten öffnet und Texte mit Komma kein
Anführungszeichen brauchen; der Korrektor liest Semikolon, Komma und Tab.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from bw_gui.files import ExportResult, ExportService, bytes_writer

from kartograph.infrastructure.exporters.csv_bytes import csv_file_bytes
from kartograph.infrastructure.exporters.export_service import export_through_service

COLUMN_CSV_DELIMITER = ";"


def column_csv_bytes(rows: Sequence[Sequence[str]]) -> bytes:
    """Dateiinhalt der Spalten-CSV zu *rows* (Semikolon, UTF-8 mit BOM, CRLF).

    Args:
        rows: Zeilen aus ``build_column_csv_rows``.
    """
    return csv_file_bytes(rows, delimiter=COLUMN_CSV_DELIMITER, bom=True)


def export_column_csv(
    rows: Sequence[Sequence[str]], output_path: Path, *, service: ExportService | None = None
) -> ExportResult:
    """Schreibt *rows* über den Export-Dienst nach *output_path* (atomar, Sperrprüfung vorher).

    Args:
        rows: Zeilen aus ``build_column_csv_rows``.
        output_path: Zieldatei (wird ersetzt; der Dateidialog fragt vorher).
        service: Export-Dienst (Tests); ``None`` nimmt den der App.

    Returns:
        Ergebnis des Export-Dienstes (geschrieben oder erwarteter Fehler wie "Datei geöffnet").
    """
    return export_through_service("csv", output_path, bytes_writer(column_csv_bytes(rows)), service=service)
