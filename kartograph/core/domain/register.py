"""Register: Personen und Lerngruppen, die einzige Quelle für Namen und Zugehörigkeit.

Eine Klasse ist eine Lerngruppe der Art ``CLASS``; ein Kurs mit Personen aus
mehreren Klassen hat eine Lerngruppe der Art ``COURSE_GROUP``. Wer dazugehört,
steht nur an der Lerngruppe. Die Stammklasse einer Person wird daraus
abgeleitet (``Register.home_classes``) und nirgends gespeichert.

Alle Objekte sind unveränderlich; Änderungen liefern die Funktionen in
``core/usecases/register_usecases.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType

from stammbuch.learning_group import group_name_key

from kartograph.core.domain.student_id import StudentId


class RegisterError(ValueError):
    """Eine Änderung am Register ist nicht möglich; der Text ist für die Oberfläche bestimmt."""


class GroupKind(Enum):
    """Art einer Lerngruppe; der Wert steht in der Registerdatei."""

    CLASS = "klasse"
    COURSE_GROUP = "kursgruppe"


GROUP_KIND_LABELS = {GroupKind.CLASS: "Klasse", GroupKind.COURSE_GROUP: "Kurs aus mehreren Klassen"}
"""Anzeigetexte der Arten in Auswahlreihenfolge."""


@dataclass(frozen=True, slots=True)
class PersonName:
    """Name einer Person, wie er im Register steht (Teile bereits über ``normalize_name_part``).

    Attributes:
        first_name: Offizieller Vorname.
        last_name: Nachname.
        nickname: Spitzname, leer ohne.
    """

    first_name: str = ""
    last_name: str = ""
    nickname: str = ""

    def is_named(self) -> bool:
        """Ob irgendein Namensteil gesetzt ist (gleiche Regel wie ``Student.is_named``)."""
        return bool(self.first_name or self.last_name or self.nickname)

    def list_label(self) -> str:
        """„Nachname, Vorname“ für Listen; ohne Nachnamen steht der Vor- oder Spitzname allein."""
        return ", ".join(part for part in (self.last_name, self.first_name or self.nickname) if part)


@dataclass(frozen=True, slots=True)
class LearningGroup:
    """Eine Klasse oder Kursgruppe.

    Attributes:
        group_id: Stabile ID; bleibt beim Umbenennen gleich.
        name: Eindeutiger Name (``stammbuch.learning_group.normalize_group_name``).
        kind: Klasse oder Kursgruppe.
        member_ids: Mitglieder in Reihenfolge der Aufnahme, ohne Doppelte.
    """

    group_id: str
    name: str
    kind: GroupKind
    member_ids: tuple[StudentId, ...] = ()


@dataclass(frozen=True, slots=True)
class Register:
    """Alle Personen und Lerngruppen eines Planordners.

    Invarianten (hergestellt von den Usecases, geprüft beim Lesen der Datei):
    Gruppennamen sind eindeutig, jedes Mitglied steht in ``persons``, und jede
    Person gehört zu mindestens einer Lerngruppe.

    Attributes:
        persons: Name je Personen-ID.
        groups: Lerngruppen in Reihenfolge des Anlegens.
    """

    persons: Mapping[StudentId, PersonName] = field(default_factory=lambda: MappingProxyType({}))
    groups: tuple[LearningGroup, ...] = ()

    def group_by_id(self, group_id: str) -> LearningGroup | None:
        """Liefert die Lerngruppe mit *group_id*, sonst ``None``.

        Args:
            group_id: ID der Lerngruppe.
        """
        return next((group for group in self.groups if group.group_id == group_id), None)

    def group_by_name(self, name: str) -> LearningGroup | None:
        """Liefert die Lerngruppe mit *name* (ohne Groß-/Kleinschreibung), sonst ``None``.

        Args:
            name: Normalisierter Name.
        """
        key = group_name_key(name)
        return next((group for group in self.groups if group_name_key(group.name) == key), None)

    def groups_of(self, person_id: StudentId) -> tuple[LearningGroup, ...]:
        """Alle Lerngruppen, in denen die Person Mitglied ist.

        Args:
            person_id: ID der Person.
        """
        return tuple(group for group in self.groups if person_id in group.member_ids)

    def home_classes(self, person_id: StudentId) -> tuple[LearningGroup, ...]:
        """Stammklassen der Person, abgeleitet aus der Mitgliedschaft.

        Meist eine. Mehrere sind möglich, solange eine Klasse des vergangenen
        Schuljahrs noch nicht gelöscht ist; keine, wenn die Klasse nicht erfasst ist.

        Args:
            person_id: ID der Person.
        """
        return tuple(group for group in self.groups_of(person_id) if group.kind is GroupKind.CLASS)
