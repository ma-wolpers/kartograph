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

Noten stehen in Schulnoten-Plänen als Trendnote in der Datei (``"2-"`` statt
``"2.3"``, ``grade_trend``), weil der Korrektor sie unverändert auf den
Rückmeldebogen schreibt (Entscheidung der Nutzerin 2026-12-23: umgerechnet wird
hier, damit die Ankertabelle nur im Kartograph steht).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from kartograph.core.domain.grade_scale import SCALE_SCHOOL_1_6, scale_for
from kartograph.core.domain.grade_trend import trend_text
from kartograph.core.domain.models_v4 import Student
from kartograph.core.domain.permanent_absence import active_students
from kartograph.core.domain.student_naming import compute_display_names, name_sort_key

COLUMN_CSV_NAME_HEADER = "Name"
"""Kopf der Namensspalte; der Kopf der Wertespalte ist der Spaltentitel der Datenansicht."""

_COLUMN_CSV_NAME_FORMAT = "Vorname"
"""Namensformat der Datei: (Spitz-)Vorname, mit Eindeutigkeits-Modus um Nachnamen-Buchstaben ergänzt."""


def column_csv_value_of(
    cell_text_of: Callable[[Student], str], *, holds_grade: bool, scale_id: str
) -> Callable[[Student], str]:
    """Wert einer Person für die Spalten-CSV: der Zelltext, Schulnoten als Trendnote.

    Args:
        cell_text_of: Zellwert einer Person, wie die Datenansicht ihn kopiert.
        holds_grade: Ob die Spalte Noten enthält (``DocColumnAxis.holds_grade_value``);
            Notizen und Doku bleiben, wie sie sind, auch wenn dort eine Zahl steht.
        scale_id: Notenskala des Plans. GRENZE: Punkte (0–15) bleiben Zahlen.

    Returns:
        *cell_text_of* selbst oder eine Funktion, die dessen Text in eine Trendnote umschreibt.
    """
    if not holds_grade or scale_for(scale_id).scale_id != SCALE_SCHOOL_1_6:
        return cell_text_of
    return lambda student: trend_text(cell_text_of(student))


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
