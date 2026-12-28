"""Übernahme alter Pläne: Lerngruppe, Fach und Halbjahr aus dem alten Plan vorschlagen (rein).

Alte Pläne nennen das alles höchstens im Namen („gr6 Mathe“). Die Vorschläge füllen
nur die Felder vor; die Lehrkraft bestätigt sie.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date

from stammbuch.subjects import COURSE_SUBJECT_TO_SHORT

from kartograph.core.domain.models_v4 import SeatingPlan

_SHORTEST_ABBREVIATION = 3
"""„Mat“ und „Info“ gelten als Fach, „In“ nicht."""


def suggest_subject(plan_name: str) -> str:
    """Fachkürzel, das der Planname nennt, sonst leer.

    Args:
        plan_name: Name des alten Plans, z. B. ``"gr6 Mathe"``.
    """
    return next((short for word in _words(plan_name) if (short := _subject_of(word))), "")


def suggest_group_name(plan_name: str, known: Iterable[str]) -> str:
    """Name der Lerngruppe, den der Planname nennt, sonst leer.

    Args:
        plan_name: Name des alten Plans.
        known: Namen vorhandener Lerngruppen; sie gehen vor.

    Returns:
        Eine vorhandene Lerngruppe oder das erste Wort aus Buchstaben und Ziffern
        (``gr6``, ``10b``), ohne Halbjahre wie ``26-2``.
    """
    words = _words(plan_name)
    existing = {name.casefold(): name for name in known}
    for candidate in (plan_name.strip(), *words):
        if candidate.casefold() in existing:
            return existing[candidate.casefold()]
    return next((word for word in words if re.search(r"\d", word) and re.search(r"[^\W\d_]", word)), "")


def documented_days(plan: SeatingPlan) -> tuple[date, date] | None:
    """Erster und letzter Tag der Tagesdoku, ``None`` ohne Einträge.

    Args:
        plan: Alter Plan.
    """
    days = []
    for book in plan.course_books:
        for session in book.documentation.sessions:
            try:
                days.append(date.fromisoformat(session.date))
            except ValueError:
                continue  # a hand-edited date only costs the suggestion
    return (min(days), max(days)) if days else None


def _words(text: str) -> list[str]:
    """Wörter eines Plannamens; Bindestriche trennen, weil Dateinamen sie als Leerzeichen nutzen."""
    return [word for word in re.split(r"[\s,;_()/-]+", text) if word]


def _subject_of(word: str) -> str:
    """Kürzel zu einem Wort: das Kürzel selbst oder ein Anfang des Fachnamens."""
    folded = word.casefold()
    for name, short in COURSE_SUBJECT_TO_SHORT.items():
        if folded == short.casefold():
            return short
        if len(folded) >= _SHORTEST_ABBREVIATION and name.casefold().startswith(folded):
            return short
    return ""
