"""Übernahme alter Pläne: Widersprüche zweier Pläne derselben Lerngruppe finden (rein).

Was sich verlustfrei zusammenführen lässt (Notizzeilen, Farbpunkte, verschiedene
Spalten), ist kein Widerspruch. Alles andere wird der Lehrkraft gezeigt; geraten
wird nie. Die Personen beider Pläne tragen hier schon dieselben IDs
(``takeover_merge.with_person_ids``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from kartograph.core.domain.color_order import PaletteEntryTuple, palette_by_key, palette_color, palette_order
from kartograph.core.domain.models_v4 import NoteColumn, SeatingPlan, Student
from kartograph.core.usecases.v4.color_usecases import palette_meaning, used_color_tags

KEEP, TAKE = "keep", "take"
"""Antworten: Stand der Lerngruppe behalten oder den des übernommenen Plans nehmen."""
RECOLOR = "recolor:"
"""Antwort bei Farben: Die Farbe des übernommenen Plans wird zur freien Farbe hinter dem Doppelpunkt."""


@dataclass(frozen=True, slots=True)
class TakeoverConflict:
    """Eine Stelle, an der sich beide Pläne widersprechen.

    Attributes:
        key: Eindeutige Stelle, z. B. ``("symbol", person_id, "Laptop")``.
        question: Text für die Oberfläche, z. B. ``"Laptop bei Müller, Anna"``.
        options: Mögliche Antworten als ``(Wert, Beschriftung)``.
    """

    key: tuple[str, ...]
    question: str
    options: tuple[tuple[str, str], ...]


def matching_column(target: SeatingPlan, column: NoteColumn) -> NoteColumn | None:
    """Notizspalte der Lerngruppe, in die *column* aufgeht: gleicher Titel und Typ, sonst ``None``.

    Args:
        target: Plan der Lerngruppe.
        column: Spalte des übernommenen Plans.
    """
    title = column.title.strip().casefold()
    return next((c for c in target.note_columns if c.kind == column.kind and c.title.strip().casefold() == title), None)


def same_color_meaning(target: SeatingPlan, incoming: SeatingPlan, key: str) -> bool:
    """Ob eine Farbe (oder Ja/Nein-Spalte) in beiden Plänen dasselbe bedeutet.

    Args:
        target: Plan der Lerngruppe.
        incoming: Übernommener Plan.
        key: Farbschlüssel.
    """
    ours, theirs = (palette_meaning(plan, key).strip().casefold() for plan in (target, incoming))
    return ours == theirs


def find_conflicts(
    target: SeatingPlan, incoming: SeatingPlan, color_palette: Sequence[PaletteEntryTuple]
) -> list[TakeoverConflict]:
    """Alle Widersprüche in Anzeigereihenfolge; leer, wenn sich beide Pläne vertragen.

    Args:
        target: Plan der Lerngruppe.
        incoming: Zu übernehmender Plan mit denselben Personen-IDs.
        color_palette: Farbpalette (Namen und freie Farben).
    """
    conflicts = _color_conflicts(target, incoming, color_palette) + _definition_conflicts(target, incoming)
    for student in incoming.classroom.students:
        known = target.student_by_id(student.student_id)
        if known is not None and student.is_named():
            conflicts += _person_conflicts(target, incoming, known, student)
    return conflicts


def _color_conflicts(
    target: SeatingPlan, incoming: SeatingPlan, color_palette: Sequence[PaletteEntryTuple]
) -> list[TakeoverConflict]:
    """Farben und Ja/Nein-Spalten, die in beiden Plänen vorkommen, aber Verschiedenes bedeuten."""
    ours, theirs = (used_color_tags(plan) | plan.color_palette.keys() for plan in (target, incoming))
    labels, order = palette_by_key(color_palette), palette_order(color_palette)
    free = [key for key in order if key not in ours | theirs]
    shared = [key for key in order if key in ours & theirs] + sorted((ours & theirs) - set(order))
    conflicts = []
    for key in shared:
        if same_color_meaning(target, incoming, key):
            continue
        here, there = (palette_meaning(plan, key) or "ohne Bedeutung" for plan in (target, incoming))
        options = [(KEEP, f"alles als „{here}“"), (TAKE, f"alles als „{there}“")]
        if free and key in order:  # jede kollidierende Farbe bekommt eine eigene freie, solange welche übrig sind
            new_key = free.pop(0)
            options.insert(0, (RECOLOR + new_key, f"beides behalten, „{there}“ wird {palette_color(labels, new_key)[0]}"))
        label = labels[key][0] if key in labels else "Ja/Nein-Spalte"
        conflicts.append(TakeoverConflict(("color", key), f"{label}: „{here}“ oder „{there}“?", tuple(options)))
    return conflicts


def _definition_conflicts(target: SeatingPlan, incoming: SeatingPlan) -> list[TakeoverConflict]:
    """Eigene Symbole und Symbol-Anpassungen, die in beiden Plänen verschieden definiert sind."""
    conflicts = []
    for symbol_id, theirs in incoming.custom_symbols.items():
        ours = target.custom_symbols.get(symbol_id)
        if ours is not None and ours != theirs:
            conflicts.append(_either(("custom_symbol", symbol_id), "Eigenes Symbol", ours.meaning, theirs.meaning))
    for symbol, theirs in incoming.symbol_overrides.items():
        ours = target.symbol_overrides.get(symbol)
        if ours is not None and ours != theirs:
            conflicts.append(_either(("override", symbol), f"Anpassung von „{symbol}“", ours.name or "Lerngruppe", theirs.name or "alter Plan"))
    return conflicts


def _person_conflicts(
    target: SeatingPlan, incoming: SeatingPlan, known: Student, student: Student
) -> list[TakeoverConflict]:
    """Verschiedene Symbolstärken, Notizwerte oder Abwesenheit derselben Person."""
    person_id, name = str(student.student_id), known.display_name()
    conflicts = []
    for symbol, strength in student.diagnostic.symbols.items():
        ours = known.diagnostic.symbols.get(symbol, strength)
        if ours != strength:
            conflicts.append(_either(("symbol", person_id, symbol), f"{symbol} bei {name}", f"Stärke {ours}", f"Stärke {strength}"))
    for column in incoming.note_columns:
        same = matching_column(target, column)
        theirs = student.diagnostic.note_values.get(column.column_id, "")
        ours = known.diagnostic.note_values.get(same.column_id, "") if same is not None else ""
        if ours and theirs and ours != theirs:
            conflicts.append(_either(("note", person_id, column.column_id), f"{column.title} bei {name}", ours, theirs))
    if known.permanently_absent != student.permanently_absent:
        labels = {True: "dauerhaft abwesend", False: "anwesend"}
        conflicts.append(_either(
            ("absent", person_id), f"Status von {name}", labels[known.permanently_absent], labels[student.permanently_absent]
        ))
    return conflicts


def _either(key: tuple[str, ...], question: str, ours: str, theirs: str) -> TakeoverConflict:
    """Widerspruch mit genau zwei Antworten."""
    return TakeoverConflict(key, question, ((KEEP, ours), (TAKE, theirs)))
