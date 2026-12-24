"""Trendnoten: eine Schulnote als ``"2-"`` statt ``"2.3"`` (rein, Tk-frei).

Ziel ist die Spalten-CSV für den Korrektor: Auf dem Rückmeldebogen sollen
keine Kommazahlen stehen, sondern Trendnoten (Wunsch der Nutzerin 2026-12-23).

Keine eigene Tabelle: Die Stufen kommen aus der Ankertabelle
``grade_scale.POINTS_TO_GRADE``. Jeder Anker liegt auf einer ganzen Note
(``"2"``), 0,3 darüber (``"2-"``) oder 0,3 darunter (``"2+"``). Welche Stufe
eine Note hat, entscheidet die Einrast-Regel von ``grade_scale.grade_to_points``:

* Ganze Punkte ergeben die Stufe des Ankers (2.1 → 11 P. → ``"2"``,
  2.3 → ``"2-"``, 0.7 → ``"1+"``).
* Halbe Punkte liegen mittig zwischen zwei Stufen. Haben beide dieselbe Zahl,
  steht das Vorzeichen in Klammern (2.15 → ``"2(-)"``, 1.85 → ``"2(+)"``),
  sonst beide Zahlen mit Bindestrich (2.5 → ``"2-3"``, 1.5 → ``"1-2"``).
  Beides ist die Entscheidung der Nutzerin vom 2026-12-23.

GRENZE: Nur für Schulnoten (1–6). Punkte (0–15) bleiben Zahlen; dort gibt es
keine Trendnote.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from kartograph.core.domain.grade_scale import POINTS_TO_GRADE, grade_to_points, parse_decimal_input

_SIGN_BY_OFFSET: dict[Decimal, str] = {Decimal("-0.3"): "+", Decimal("0.0"): "", Decimal("0.3"): "-"}
"""Abstand des Ankers zur ganzen Note → Vorzeichen der Stufe (1.7 = 2 - 0.3 → ``"+"``)."""


def _step_of_points(points: int) -> tuple[int, str]:
    """Stufe einer glatten Punktzahl als (ganze Note, Vorzeichen), abgeleitet aus der Ankertabelle.

    Args:
        points: Punktzahl 0–15 (Index in ``POINTS_TO_GRADE``).

    Returns:
        z. B. ``(2, "-")`` für 10 Punkte (Anker 2.3).
    """
    anchor = POINTS_TO_GRADE[points]
    whole = anchor.to_integral_value(rounding=ROUND_HALF_UP)
    return int(whole), _SIGN_BY_OFFSET[anchor - whole]


def trend_label(grade: float) -> str:
    """Schreibt eine Schulnote als Trendnote (Regeln im Modul-Docstring).

    Args:
        grade: Schulnote; Werte außerhalb 0.7–6.0 werden wie in
            ``grade_to_points`` begrenzt.

    Returns:
        Die Trendnote, z. B. ``"2-"``, ``"2-3"`` oder ``"2(+)"``.

    Examples:
        ``2.1 → "2"``, ``2.3 → "2-"``, ``2.5 → "2-3"``, ``2.15 → "2(-)"``,
        ``1.85 → "2(+)"``, ``3.67 → "4+"``, ``6.0 → "6"``.
    """
    points = grade_to_points(grade)
    if points == int(points):
        whole, sign = _step_of_points(int(points))
        return f"{whole}{sign}"
    better_whole, better_sign = _step_of_points(int(points) + 1)
    worse_whole, worse_sign = _step_of_points(int(points))
    if better_whole == worse_whole:
        return f"{better_whole}({better_sign or worse_sign})"
    return f"{better_whole}-{worse_whole}"


def trend_text(text: str) -> str:
    """Ersetzt eine als Text angezeigte Schulnote durch ihre Trendnote.

    Versteht die Formen, in denen die Datenansicht Noten zeigt: Eingabeform
    (``"2.3"``), Gesamtnote (``"3.67"``) und vorläufige Gesamtnote in
    Klammern (``"(3)"``, die Klammern bleiben). Leere Zellen und Text, der
    keine Zahl ist, bleiben unverändert.

    Args:
        text: Zellwert einer Notenspalte.

    Returns:
        Die Trendnote oder *text* unverändert.

    Examples:
        ``"2.3" → "2-"``, ``"(3)" → "(3)"``, ``"2,5" → "2-3"``, ``"" → ""``.
    """
    raw = text.strip()
    provisional = raw.startswith("(") and raw.endswith(")")
    number = raw[1:-1] if provisional else raw
    try:
        label = trend_label(parse_decimal_input(number))
    except (ValueError, ArithmeticError):  # keine Zahl (ArithmeticError: Decimal-Fehler bei "nan"/"inf")
        return text
    return f"({label})" if provisional else label
