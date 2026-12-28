"""Änderungen am Register (rein): jede Funktion liefert ein neues ``Register``.

Gleiche Namen werden nie zusammengelegt: Zwei „Anna“ sind zwei Personen, bis die
Lehrkraft etwas anderes sagt. Wer in keiner Lerngruppe mehr steht, verschwindet
aus dem Register (``_with_groups``), damit keine Namen ohne Zweck liegen bleiben.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from stammbuch.learning_group import normalize_group_name

from kartograph.core.domain.register import GroupKind, LearningGroup, PersonName, Register, RegisterError
from kartograph.core.domain.student_id import StudentId


@dataclass(frozen=True, slots=True)
class NameConflict:
    """Eine Person wurde hier und an anderer Stelle verschieden umbenannt.

    Attributes:
        person_id: Betroffene Person.
        kept: Name im Register; er bleibt stehen.
        rejected: Hier eingegebener Name, der nicht übernommen wurde.
    """

    person_id: StudentId
    kept: PersonName
    rejected: PersonName


class NamesNotTransferredError(Exception):
    """Namen blieben im Register, wie sie waren, weil sie anderswo anders geändert wurden.

    Der Ausnahmetext nennt absichtlich keine Namen: Er landet im Log.

    Attributes:
        conflicts: Die einzelnen Fälle für die Anzeige.
    """

    def __init__(self, conflicts: tuple[NameConflict, ...]) -> None:
        """Legt die Meldung an.

        Args:
            conflicts: Nicht übernommene Umbenennungen.
        """
        super().__init__(f"{len(conflicts)} Umbenennung(en) nicht ins Register übernommen")
        self.conflicts = conflicts


def create_group(register: Register, name: str, kind: GroupKind) -> tuple[Register, LearningGroup]:
    """Legt eine leere Lerngruppe an.

    Args:
        register: Bisheriger Stand.
        name: Gewünschter Name; wird normalisiert.
        kind: Klasse oder Kursgruppe.

    Returns:
        Neues Register und die angelegte Lerngruppe.

    Raises:
        RegisterError: Der Name ist unbrauchbar oder schon vergeben.
    """
    group = LearningGroup(uuid.uuid4().hex, _free_name(register, name), kind)
    return replace(register, groups=(*register.groups, group)), group


def find_group(register: Register, name: str) -> LearningGroup | None:
    """Lerngruppe zu einem eingegebenen Namen, ``None``, wenn es sie nicht gibt.

    Args:
        register: Bisheriger Stand.
        name: Eingabe; wird normalisiert.

    Raises:
        RegisterError: Der Name ist unbrauchbar.
    """
    return register.group_by_name(_clean_name(name))


def rename_group(register: Register, group_id: str, name: str) -> Register:
    """Benennt eine Lerngruppe um; Groß-/Kleinschreibung allein darf sich ändern.

    Args:
        register: Bisheriger Stand.
        group_id: Umzubenennende Lerngruppe.
        name: Neuer Name; wird normalisiert.

    Raises:
        RegisterError: Unbekannte Lerngruppe, unbrauchbarer oder vergebener Name.
    """
    group = _require_group(register, group_id)
    return _with_group(register, replace(group, name=_free_name(register, name, own_id=group_id)))


def delete_group(register: Register, group_id: str) -> Register:
    """Entfernt eine Lerngruppe samt den Personen, die in keiner anderen stehen.

    Args:
        register: Bisheriger Stand.
        group_id: Zu entfernende Lerngruppe.

    Raises:
        RegisterError: Unbekannte Lerngruppe.
    """
    _require_group(register, group_id)
    return _with_groups(register, tuple(g for g in register.groups if g.group_id != group_id))


def copy_group(register: Register, group_id: str, name: str) -> tuple[Register, LearningGroup]:
    """Legt eine zweite Lerngruppe mit denselben Personen an (dieselben IDs, keine neuen Personen).

    Args:
        register: Bisheriger Stand.
        group_id: Vorlage.
        name: Name der neuen Lerngruppe.

    Raises:
        RegisterError: Unbekannte Vorlage, unbrauchbarer oder vergebener Name.
    """
    source = _require_group(register, group_id)
    group = LearningGroup(uuid.uuid4().hex, _free_name(register, name), source.kind, source.member_ids)
    return replace(register, groups=(*register.groups, group)), group


def restore_group(
    register: Register, group: LearningGroup, names: Mapping[StudentId, PersonName]
) -> Register:
    """Stellt eine gelöschte Lerngruppe samt Personen wieder her.

    Personen, die das Register noch kennt, behalten ihren heutigen Namen.

    Args:
        register: Bisheriger Stand.
        group: Lerngruppe, wie sie vor dem Löschen war.
        names: Namen der Mitglieder zum Zeitpunkt des Löschens.

    Raises:
        RegisterError: Der Name ist inzwischen vergeben.
    """
    _free_name(register, group.name, own_id=group.group_id)
    persons = {**names, **register.persons}
    members = tuple(person_id for person_id in group.member_ids if person_id in persons)
    others = tuple(g for g in register.groups if g.group_id != group.group_id)
    return _with_groups(Register(MappingProxyType(persons), others), (*others, replace(group, member_ids=members)))


def add_members(register: Register, group_id: str, person_ids: Iterable[StudentId]) -> Register:
    """Nimmt vorhandene Personen in eine Lerngruppe auf (z. B. aus Klassen in eine Kursgruppe).

    Args:
        register: Bisheriger Stand.
        group_id: Aufnehmende Lerngruppe.
        person_ids: Aufzunehmende Personen; schon vorhandene Mitglieder bleiben an ihrem Platz.

    Raises:
        RegisterError: Unbekannte Lerngruppe oder Person.
    """
    group = _require_group(register, group_id)
    wanted = list(person_ids)
    if any(person_id not in register.persons for person_id in wanted):
        raise RegisterError("Diese Person steht nicht im Register.")
    return _with_group(register, replace(group, member_ids=_unique((*group.member_ids, *wanted))))


def add_person(register: Register, group_id: str, name: PersonName) -> tuple[Register, StudentId]:
    """Legt eine neue Person an und nimmt sie in die Lerngruppe auf.

    Args:
        register: Bisheriger Stand.
        group_id: Aufnehmende Lerngruppe.
        name: Name der Person.

    Returns:
        Neues Register und die ID der Person.

    Raises:
        RegisterError: Unbekannte Lerngruppe oder leerer Name.
    """
    if not name.is_named():
        raise RegisterError("Die Person braucht einen Namen.")
    person_id = StudentId.new()
    grown = replace(register, persons=MappingProxyType({**register.persons, person_id: name}))
    return add_members(grown, group_id, (person_id,)), person_id


def remove_members(register: Register, group_id: str, person_ids: Iterable[StudentId]) -> Register:
    """Nimmt Personen aus einer Lerngruppe; ohne weitere Lerngruppe verschwinden sie ganz.

    Args:
        register: Bisheriger Stand.
        group_id: Betroffene Lerngruppe.
        person_ids: Zu entfernende Personen; Nichtmitglieder werden übergangen.

    Raises:
        RegisterError: Unbekannte Lerngruppe.
    """
    group = _require_group(register, group_id)
    leaving = set(person_ids)
    kept = tuple(person_id for person_id in group.member_ids if person_id not in leaving)
    return _with_group(register, replace(group, member_ids=kept))


def merge_group_edit(
    register: Register,
    group_id: str,
    before: Mapping[StudentId, PersonName],
    after: Mapping[StudentId, PersonName],
) -> tuple[Register, tuple[NameConflict, ...]]:
    """Überträgt, was ein geöffneter Plan an Namen und Mitgliedern geändert hat.

    Dreiwege-Vergleich: *before* ist der Stand beim Laden, *after* der jetzige
    im Plan, *register* der frisch gelesene der Datei. Nur der Unterschied
    zwischen *before* und *after* wird übertragen; alles andere im Register
    (Umbenennung aus einer anderen Lerngruppe oder vom zweiten Rechner,
    Mitglieder ohne Platz) bleibt unberührt. Wer anderswo entfernt wurde, kommt
    durch das Speichern eines noch offenen Plans nicht zurück, außer die
    Lehrkraft benennt die Person dort neu.

    Wurde dieselbe Person hier und dort verschieden umbenannt, bleibt der Name
    im Register stehen und der hier eingegebene wird als Konflikt gemeldet.

    Args:
        register: Frisch gelesener Stand.
        group_id: Lerngruppe des Plans.
        before: Benannte Personen des Plans beim Laden oder letzten Speichern.
        after: Benannte Personen des Plans jetzt.

    Returns:
        Neues Register (dasselbe Objekt, wenn nichts zu übertragen war) und die Konflikte.

    Raises:
        RegisterError: Die Lerngruppe gibt es nicht mehr.
    """
    group = _require_group(register, group_id)
    persons = dict(register.persons)
    conflicts: list[NameConflict] = []
    for person_id, name in after.items():
        known, base = persons.get(person_id), before.get(person_id)
        if name == base:
            continue
        if known is not None and known not in (base, name):
            conflicts.append(NameConflict(person_id, kept=known, rejected=name))
        else:
            persons[person_id] = name

    left = before.keys() - after.keys()
    joined = [person_id for person_id, name in after.items() if name != before.get(person_id)]
    members = _unique((*(m for m in group.member_ids if m not in left), *joined))
    if persons == dict(register.persons) and members == group.member_ids:
        return register, tuple(conflicts)
    grown = replace(register, persons=MappingProxyType(persons))
    return _with_group(grown, replace(group, member_ids=members)), tuple(conflicts)


def _require_group(register: Register, group_id: str) -> LearningGroup:
    """Liefert die Lerngruppe oder meldet, dass es sie nicht (mehr) gibt."""
    group = register.group_by_id(group_id)
    if group is None:
        raise RegisterError("Diese Lerngruppe steht nicht (mehr) im Register.")
    return group


def _free_name(register: Register, name: str, *, own_id: str | None = None) -> str:
    """Normalisiert *name* und prüft, dass ihn keine andere Lerngruppe trägt.

    Args:
        register: Bisheriger Stand.
        name: Gewünschter Name.
        own_id: Lerngruppe, die den Namen selbst tragen darf (Umbenennen).
    """
    clean = _clean_name(name)
    taken = register.group_by_name(clean)
    if taken is not None and taken.group_id != own_id:
        raise RegisterError(f"Die Lerngruppe „{taken.name}“ gibt es schon.")
    return clean


def _clean_name(name: str) -> str:
    """Normalisiert *name*; unbrauchbare Namen werden zum ``RegisterError``."""
    try:
        return normalize_group_name(name)
    except ValueError as error:
        raise RegisterError(str(error)) from error


def _with_group(register: Register, group: LearningGroup) -> Register:
    """Ersetzt die Lerngruppe gleicher ID und räumt Personen ohne Lerngruppe weg."""
    return _with_groups(register, tuple(group if g.group_id == group.group_id else g for g in register.groups))


def _with_groups(register: Register, groups: tuple[LearningGroup, ...]) -> Register:
    """Setzt die Lerngruppen und behält nur Personen, die in einer davon stehen."""
    needed = {person_id for group in groups for person_id in group.member_ids}
    persons = {person_id: name for person_id, name in register.persons.items() if person_id in needed}
    return Register(MappingProxyType(persons), groups)


def _unique(person_ids: Iterable[StudentId]) -> tuple[StudentId, ...]:
    """Entfernt Doppelte, Reihenfolge bleibt."""
    return tuple(dict.fromkeys(person_ids))
