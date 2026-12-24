"""Schreibt eine für Namenfit importierbare CSV-Datei.

Reine I/O-Schicht: die eigentliche Rasterberechnung (Tischgruppen-Spaltenblöcke,
Namensauflösung, Validierung) liegt vollständig in
``kartograph/core/domain/namenfit_csv_export.py``. Geschrieben wird über den
Export-Dienst (``export_service.py``): atomar, mit Sperrprüfung vor dem Schreiben.
"""

from __future__ import annotations

from pathlib import Path

from bw_gui.files import ExportResult, ExportService, bytes_writer

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.namenfit_csv_export import build_namenfit_rows
from kartograph.infrastructure.exporters.csv_bytes import csv_file_bytes
from kartograph.infrastructure.exporters.export_service import export_through_service


def namenfit_csv_bytes(rows: list[list[str]]) -> bytes:
    """Die CSV-Datei zu *rows*: UTF-8 ohne BOM, Standard-CSV-Dialekt (Komma, Zeilenende CRLF).

    Byte-gleich mit dem früheren ``open(path, "w", newline="", encoding="utf-8")``
    + ``csv.writer``; genau das Format, das Namenfits Import erwartet
    (Erzeugung über das gemeinsame ``csv_file_bytes``).

    Args:
        rows: Zeilen aus ``build_namenfit_rows``.
    """
    return csv_file_bytes(rows)


def export_namenfit_csv(
    plan: SeatingPlan,
    output_path: Path,
    *,
    name_format: str,
    disambiguate_colliding_names: bool = True,
    service: ExportService | None = None,
) -> ExportResult:
    """Exportiert *plan* als Namenfit-kompatible CSV-Datei nach *output_path*.

    Die Zeilen werden vollständig berechnet, bevor etwas geschrieben wird; ein
    Fachfehler (z. B. doppelte Namen) lässt die Zieldatei unberührt.

    Args:
        plan: Zu exportierender Sitzplan.
        output_path: Zieldatei (wird ersetzt, falls vorhanden; der Dateidialog fragt vorher).
        name_format: Eines der ``NAME_FORMAT_OPTIONS`` aus ``settings.py``.
        disambiguate_colliding_names: Siehe ``build_namenfit_rows()``.
        service: Export-Dienst (Tests); ``None`` nimmt den der App.

    Returns:
        Ergebnis des Export-Dienstes: geschriebene Datei oder erwarteter Fehler
        (Datei geöffnet, schreibgeschützt ...).

    Raises:
        UngroupedStudentsError: Siehe ``build_namenfit_rows()``.
        DuplicateDisplayNamesError: Siehe ``build_namenfit_rows()``.
    """
    rows = build_namenfit_rows(plan, name_format, disambiguate_colliding_names)
    return export_through_service("csv", output_path, bytes_writer(namenfit_csv_bytes(rows)), service=service)
