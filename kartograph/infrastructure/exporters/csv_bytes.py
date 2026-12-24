"""Die eine Stelle, die CSV-Zeilen in Dateibytes verwandelt (alle CSV-Exporte).

Geschrieben wird danach über den Export-Dienst (``export_service.export_through_service``
mit ``bytes_writer``); hier entsteht nur der Inhalt.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence

_UTF8_BOM = "\ufeff"


def csv_file_bytes(rows: Sequence[Sequence[str]], *, delimiter: str = ",", bom: bool = False) -> bytes:
    """UTF-8-Bytes einer CSV-Datei aus *rows* (Standard-CSV-Dialekt, Zeilenende CRLF).

    Args:
        rows: Zeilen, jede eine Folge von Zelltexten.
        delimiter: Feldtrenner (Namenfit erwartet ``","``, Excel in deutscher
            Einstellung öffnet ``";"`` ohne Rückfrage in Spalten).
        bom: Ob ein UTF-8-BOM vorangestellt wird (Excel erkennt Umlaute nur damit).

    Returns:
        Der Dateiinhalt.
    """
    buffer = io.StringIO(newline="")
    if bom:
        buffer.write(_UTF8_BOM)
    csv.writer(buffer, delimiter=delimiter).writerows(rows)
    return buffer.getvalue().encode("utf-8")
