"""Eine Spalte der Datenansicht als Namensliste mit Wert (rein, Tk-frei).

Ziel ist der Korrektor: er liest die Datei ein und vergleicht die Namen mit
den Namen seiner Klausuren (Wunsch der Nutzerin 2026-12-21). Darum steht in
der Namensspalte genau so viel, wie zum Unterscheiden nötig ist: der
(Spitz-)Vorname, bei Namensvettern ergänzt um so viele Buchstaben des
Nachnamens, bis die Namen verschieden sind ("Anna M", "Anna S"). Das ist
dieselbe Regel wie das Namensformat "Vorname" mit Eindeutigkeits-Modus
(``student_naming.compute_display_names``), unabhängig vom eingestellten
Anzeigeformat.

Aufgeführt werden alle mitzählenden Personen (``permanent_absence.active_students``),
auch mit leerer Zelle (Entscheidung der Nutzerin 2026-12-21); der Korrektor
übergeht leere Werte. Sortiert wird alphabetisch nach dem Namen der Datei.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from app.core.domain.models_v4 import Student
from app.core.domain.permanent_absence import active_students
from app.core.domain.student_naming import compute_display_names, name_sort_key

COLUMN_CSV_NAME_HEADER = "Name"
"""Kopf der Namensspalte; der Kopf der Wertespalte ist der Spaltentitel der Datenansicht."""

_COLUMN_CSV_NAME_FORMAT = "Vorname"
"""Namensformat der Datei: (Spitz-)Vorname, mit Eindeutigkeits-Modus um Nachnamen-Buchstaben ergänzt."""


def build_column_csv_rows(
    students: Iterable[Student], column_title: str, value_of: Callable[[Student], str]
) -> list[list[str]]:
    """Zeilen der Spalten-CSV: Kopf ``["Name", column_title]``, dann eine Zeile je mitzählender Person.

    Args:
        students: Alle Schülertische des Plans (unbenannte und dauerhaft
            abwesende fallen heraus; die übrigen bilden zusammen den Kontext
            für das Auflösen gleicher Vornamen).
        column_title: Spaltentitel, wie ihn die Datenansicht zeigt (z. B. "Gesamtnote").
        value_of: Zellwert einer Person als Text (Quelle: die Datenansicht,
            dieselbe Regel wie beim Kopieren einer Zelle).

    Returns:
        Kopfzeile und Datenzeilen ``[Name, Wert]``, alphabetisch nach Name.
    """
    active = active_students(students)
    names = compute_display_names(active, _COLUMN_CSV_NAME_FORMAT, disambiguate=True)
    body = sorted(([names[s.student_id], value_of(s)] for s in active), key=lambda row: name_sort_key(row[0]))
    return [[COLUMN_CSV_NAME_HEADER, column_title], *body]
