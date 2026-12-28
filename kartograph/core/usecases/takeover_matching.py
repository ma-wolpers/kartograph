"""Übernahme alter Pläne: Personen des Plans denen im Register zuordnen (rein).

Gleiche Namen werden nie still zusammengelegt. Hier entstehen nur Vorschläge mit
Reihenfolge; ob ein Vorschlag eindeutig ist oder die Lehrkraft wählen muss, steht
an jedem Eintrag.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from stammbuch.names import name_words

from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.register import LearningGroup, PersonName, Register
from kartograph.core.domain.student_id import StudentId


@dataclass(frozen=True, slots=True)
class PersonMatch:
    """Vorschlag für eine Person des alten Plans.

    Attributes:
        source_id: ID im alten Plan.
        name: Name im alten Plan.
        candidates: Mögliche Personen des Registers, die wahrscheinlichste zuerst.
        suggestion: Vorgeschlagene Person; ``None`` heißt neue Person.
        is_clear: ``False``, wenn die Lehrkraft wählen muss, bevor es weitergeht.
    """

    source_id: StudentId
    name: PersonName
    candidates: tuple[StudentId, ...] = ()
    suggestion: StudentId | None = None
    is_clear: bool = True


def match_persons(source: SeatingPlan, register: Register, group: LearningGroup | None) -> list[PersonMatch]:
    """Schlägt für jede benannte Person des alten Plans eine des Registers vor.

    Reihenfolge der Kandidaten: dieselbe ID (duplizierter Plan), gleicher Name in der
    Lerngruppe, gleicher Name anderswo, dann Namen, von denen einer den anderen enthält
    („Anna“ und „Anna Müller“). Eindeutig ist nur dieselbe ID mit gleichem Namen oder
    genau ein gleicher Name, den im alten Plan auch nur eine Person trägt.

    Args:
        source: Alter Plan (Format v4).
        register: Heutiges Register.
        group: Lerngruppe, in die übernommen wird, falls es sie schon gibt.
    """
    members = set(group.member_ids) if group is not None else set()
    known = {person_id: _word_sets(name) for person_id, name in register.persons.items()}
    names = plan_names(source)
    namesakes = Counter(frozenset(name_words(_full_name(name))) for name in names.values())

    matches = []
    for source_id, name in names.items():
        own = _word_sets(name)
        same = [person_id for person_id, words in known.items() if own & words]
        similar = [
            person_id for person_id, words in known.items()
            if person_id not in same and any(a < b or b < a for a in own for b in words)
        ]
        same_here = [person_id for person_id in same if person_id in members]
        by_id = [source_id] if source_id in known else []
        ordered = by_id + sorted(same, key=lambda p: p not in members) + sorted(similar, key=lambda p: p not in members)
        candidates = tuple(dict.fromkeys(ordered))
        if by_id and source_id in same:
            suggestion, is_clear = source_id, True
        else:
            pool = same_here or same
            unique = len(pool) == 1 and not by_id and namesakes[frozenset(name_words(_full_name(name)))] == 1
            suggestion, is_clear = (pool[0], True) if unique else (None, not candidates)
        matches.append(PersonMatch(source_id, name, candidates, suggestion, is_clear))
    return matches


def assignment_problem(choices: Mapping[StudentId, StudentId | None], names: Mapping[StudentId, PersonName]) -> str:
    """Warum eine Zuordnung nicht geht (zwei Personen auf dieselbe), sonst leer.

    Args:
        choices: Person des alten Plans → Person des Registers (``None`` = neu).
        names: Namen des Registers für die Meldung.
    """
    used = Counter(person_id for person_id in choices.values() if person_id is not None)
    twice = [_full_name(names[person_id]) for person_id, count in used.items() if count > 1]
    return f"Mehrfach zugeordnet: {', '.join(sorted(twice))}" if twice else ""


def _full_name(name: PersonName) -> str:
    """Vor- und Nachname; ohne Vorname zählt der Spitzname."""
    return f"{name.first_name or name.nickname} {name.last_name}".strip()


def _word_sets(name: PersonName) -> set[frozenset[str]]:
    """Wortmengen, unter denen eine Person bekannt ist: mit Vorname und mit Spitzname."""
    variants = {f"{first} {name.last_name}" for first in (name.first_name, name.nickname) if first} or {name.last_name}
    return {frozenset(name_words(variant)) for variant in variants} - {frozenset()}
