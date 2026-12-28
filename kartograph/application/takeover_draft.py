"""Zwischenstand des Übernahme-Assistenten, ohne Oberfläche.

Hält, was bisher entschieden ist, und leitet daraus ab, was noch zu fragen ist:
Personen, die niemand eindeutig sind, und Widersprüche zweier Pläne. Geschrieben
wird hier nichts; am Ende steht ein ``TakeOverPlanIntent``, den der Handler noch
einmal gegen den Stand auf der Festplatte prüft.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from stammbuch.learning_group import normalize_group_name

from kartograph.core.domain.color_order import PaletteEntryTuple
from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.register import GroupKind, LearningGroup, Register
from kartograph.core.domain.student_id import StudentId
from kartograph.core.intents.takeover_intents import TakeOverPlanIntent
from kartograph.core.usecases.register_usecases import find_group
from kartograph.core.usecases.takeover_conflicts import TakeoverConflict, find_conflicts
from kartograph.core.usecases.takeover_matching import PersonMatch, assignment_problem, match_persons
from kartograph.core.usecases.takeover_merge import as_group_plan, with_person_ids


class _Repository(Protocol):
    """Was der Zwischenstand vom Plan-Repository liest."""

    def load_plan(self, plan_path: Path) -> SeatingPlan: ...

    def load_register(self, plans_dir: Path) -> Register: ...

    def group_plan_path(self, plans_dir: Path, group_name: str) -> Path | None: ...


class TakeoverDraft:
    """Entscheidungen zu einem alten Plan, Schritt für Schritt."""

    def __init__(self, source_path: Path, repository: _Repository, color_palette: Sequence[PaletteEntryTuple]) -> None:
        """Lädt den alten Plan und das Register.

        Args:
            source_path: Plandatei im Format v4.
            repository: Plan-Repository (nur lesend benutzt).
            color_palette: Farbpalette für die Fragen zu Farbbedeutungen.
        """
        self.source_path = source_path
        self._repository = repository
        self._color_palette = color_palette
        self.source = repository.load_plan(source_path)
        self.register = repository.load_register(source_path.parent)
        self.target: SeatingPlan | None = None
        self.group: LearningGroup | None = None
        self.group_name = ""
        self.kind = GroupKind.CLASS
        self.course: PlanCourse | None = None
        self.grade_level: int | None = None
        self.matches: list[PersonMatch] = []
        self.choices: dict[StudentId, StudentId | None] = {}
        self.answers: dict[tuple[str, ...], str] = {}
        self.use_incoming_seats = False

    def choose_course(self, group_name: str, kind: GroupKind, course: PlanCourse, grade_level: int) -> None:
        """Legt Lerngruppe und Kurs fest; eine andere Lerngruppe setzt die Zuordnung der Personen zurück.

        Args:
            group_name: Eingegebener Name, vorhanden oder neu.
            kind: Art, falls die Lerngruppe neu entsteht.
            course: Fach und Halbjahr.
            grade_level: Jahrgangsstufe.

        Raises:
            ValueError: Name unbrauchbar, Lerngruppe im Archiv oder Kurs schon vorhanden.
        """
        name = normalize_group_name(group_name)
        group = find_group(self.register, name)
        path = self._repository.group_plan_path(self.source_path.parent, name)
        target = self._repository.load_plan(path) if path is not None else None
        if target is not None and target.has_course(course):
            raise ValueError(f"Den Kurs {course.label()} gibt es in {target.meta.name} schon.")
        if not self.matches or group != self.group:
            self.matches = match_persons(self.source, self.register, group)
            self.choices = {match.source_id: match.suggestion for match in self.matches if match.is_clear}
        self.target, self.group = target, group
        self.group_name = group.name if group is not None else name
        self.kind = group.kind if group is not None else kind
        self.course, self.grade_level = course, grade_level

    def ordered_matches(self) -> list[PersonMatch]:
        """Personen in Anzeigereihenfolge: unklare, neue, zugeordnete."""
        return sorted(self.matches, key=lambda match: (match.is_clear, match.suggestion is not None))

    def options_for(self, match: PersonMatch) -> list[StudentId]:
        """Wählbare Personen: die Kandidaten, danach die übrigen Mitglieder der Lerngruppe.

        So lässt sich auch jemand zuordnen, dessen Name im alten Plan anders geschrieben ist.

        Args:
            match: Person des alten Plans.
        """
        members = self.group.member_ids if self.group is not None else ()
        return list(dict.fromkeys((*match.candidates, *members)))

    def persons_problem(self) -> str:
        """Warum die Zuordnung noch nicht fertig ist, sonst leer."""
        missing = len(self.matches) - len(self.choices)
        if missing:
            return f"Bitte entscheide noch bei {missing} {'Person' if missing == 1 else 'Personen'}."
        return assignment_problem(self.choices, self.register.persons)

    def conflicts(self) -> list[TakeoverConflict]:
        """Widersprüche zur Lerngruppe; erst sinnvoll, wenn alle Personen zugeordnet sind.

        Antworten auf Fragen, die es nicht mehr gibt, werden dabei vergessen.
        """
        if self.target is None:
            self.answers = {}
            return []
        incoming = as_group_plan(
            with_person_ids(self.source, self.choices, self.register.persons), self.course, self.grade_level
        )
        conflicts = find_conflicts(self.target, incoming, self._color_palette)
        allowed = {conflict.key: {value for value, _label in conflict.options} for conflict in conflicts}
        self.answers = {key: value for key, value in self.answers.items() if value in allowed.get(key, ())}
        return conflicts

    def summary(self) -> list[str]:
        """Was beim Übernehmen geschieht, ein Satz je Zeile."""
        new = sum(chosen is None for chosen in self.choices.values())
        lines = [
            f"{self.course.label()} kommt als Kurs zu {self.group_name}."
            if self.target is not None
            else f"Aus dem alten Plan wird die Lerngruppe {self.group_name} mit dem Kurs {self.course.label()}.",
            f"{len(self.choices) - new} Personen zugeordnet, {new} neu.",
        ]
        if self.target is not None:
            stays, other = "des alten Plans", self.group_name
            if not self.use_incoming_seats:
                stays, other = f"von {self.group_name}", "alter Plan"
            lines.append(f"Es bleibt der Sitzplan {stays}. Der andere ({other}) wird ein Snapshot.")
        return [*lines, "Der alte Plan wandert unverändert ins Archiv. Rückgängig machen geht danach nicht mit Strg+Z."]

    def intent(self) -> TakeOverPlanIntent:
        """Alle Entscheidungen für den Handler."""
        return TakeOverPlanIntent(
            source_path=self.source_path,
            group_name=self.group_name,
            kind=self.kind,
            course=self.course,
            grade_level=self.grade_level,
            persons=dict(self.choices),
            answers=dict(self.answers),
            use_incoming_seats=self.use_incoming_seats,
        )
