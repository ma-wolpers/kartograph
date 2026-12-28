"""Löscht fällige Kurse, Lerngruppen, alte Pläne und Sicherungen.

Ablauf je Eintrag, damit ein Abbruch nichts verliert und nichts liegen lässt:

1. Merker schreiben, dann die Reste ohne Namen, jede Datei zurücklesen.
2. Merker auf „bereit“ setzen. Erst ab hier wird gelöscht.
3. Notenbuch oder Plandatei samt Lerngruppe löschen, dann alle Sicherungen, die
   davon noch etwas enthalten. Jeder Schritt verträgt Wiederholung.
4. Merker entfernen und den Lauf mit Tag und Anzahl festhalten.

``resume`` setzt beim nächsten Start fort: Vor Schritt 2 werden die halben Reste
verworfen (der Eintrag bleibt fällig), danach wird das bestätigte Löschen beendet.

GRENZE: Kopien außerhalb von Planordner und Sicherungsordner erreicht Kartograph
nicht (Exporte, Synchronisation, andere Rechner); der Dialog nennt sie.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from stammbuch.retention import Deferral, Remainder, RetentionPolicy, RetentionState
from stammbuch.retention_ledger import RetentionRun
from stammbuch.school_term import SchoolYear

from bw_gui.files import delete_file, find_files, query

from kartograph.app_info import APP_INFO
from kartograph.core.domain.leftover_data import SeatingTemplate
from kartograph.core.domain.models_v4 import SeatingPlan
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.register import Register
from kartograph.core.domain.retention_items import PlanFile, RetentionError, RetentionItem, RetentionKind
from kartograph.core.usecases.course_usecases import remove_course, sorted_courses
from kartograph.core.usecases.leftover_usecases import names_in_titles, scramble_course, seating_template
from kartograph.core.usecases.retention_usecases import backup_items, leftover_backups, plan_items
from kartograph.infrastructure.repositories.backup_files import BackupFiles, modified_on
from kartograph.infrastructure.repositories.leftover_repository import (
    LEFTOVER_DIRNAME,
    leftover_file,
    list_seating_templates,
    write_leftover,
)
from kartograph.infrastructure.repositories.plan_takeover import TAKEOVER_LABEL
from kartograph.infrastructure.repositories.retention_store import PendingDeletion, load_record, save_record
from kartograph.infrastructure.repositories.v4.json_plan_repository_v4 import JsonSeatingPlanRepositoryV4


@dataclass(frozen=True, slots=True)
class RetentionOverview:
    """Stand aller Fristen eines Planordners.

    Attributes:
        items: Alle Einträge, auch noch laufende.
        unreadable: Namen unlesbarer Plandateien; ihre Frist ist unbekannt.
        names_in_titles: Je Schlüssel die Namen, die in Überschriften ersetzt würden.
    """

    items: tuple[RetentionItem, ...]
    unreadable: tuple[str, ...]
    names_in_titles: Mapping[str, tuple[str, ...]]


class PlanRetention:
    """Fristen und Löschläufe über Pläne, Register und Sicherungen."""

    def __init__(
        self,
        plans: JsonSeatingPlanRepositoryV4,
        backups: BackupFiles,
        *,
        shuffle: Callable[[list], None] = random.SystemRandom().shuffle,
    ) -> None:
        """Verdrahtet die Teile.

        Args:
            plans: Plan-Repository; gelöscht und gespeichert wird nur darüber.
            backups: Sicherungen von Plänen und Register.
            shuffle: Mischt die Personen eines verwürfelten Notenbuchs.
        """
        self._plans = plans
        self._backups = backups
        self._shuffle = shuffle

    # --- Stand -------------------------------------------------------------

    def overview(self, plans_dir: Path, policy: RetentionPolicy, today: date) -> RetentionOverview:
        """Ermittelt alle Einträge.

        Solange eine Plandatei unlesbar ist, werden keine übrigen Sicherungen
        angeboten: Es könnten die einzigen brauchbaren Kopien genau dieses Plans sein.

        Args:
            plans_dir: Normaler Planordner.
            policy: Eingestellte Fristen.
            today: Heutiger Tag.

        Raises:
            FileServiceError: Register oder Liste der Zurückstellungen ist nicht lesbar.
        """
        register = self._plans.load_register(plans_dir)
        deferrals = load_record(plans_dir).ledger.deferrals
        files = self._plan_files(plans_dir)
        unreadable = self._unreadable(plans_dir, files)
        items = plan_items(files, policy, today, deferrals)
        if not unreadable:

            def is_past(day: date) -> bool:
                """Ob Sicherungen dieses Tages schon angekündigt oder fällig sein können."""
                year = SchoolYear.containing(day, policy.year_end)
                return policy.status(year, today).state is not RetentionState.RUNNING

            leftovers = leftover_backups(self._backups.find(is_past), [file.plan for file in files], register)
            items += backup_items(leftovers, policy, today, deferrals)
        hits = {i.key: self._names_in_titles(i, register) for i in items if i.source is not None}
        return RetentionOverview(tuple(items), unreadable, hits)

    def seating_templates(self, plans_dir: Path) -> list[SeatingTemplate]:
        """Leere Tischanordnungen aus früheren Löschläufen.

        Args:
            plans_dir: Normaler Planordner.
        """
        return list_seating_templates(plans_dir)

    def _plan_files(self, plans_dir: Path) -> list[PlanFile]:
        """Alle lesbaren Pläne aus Planordner und Archiv mit dem Tag ihrer letzten Änderung."""
        found = [*self._plans.list_plans(plans_dir), *self._plans.list_archived_plans(plans_dir)]
        return [PlanFile(path, plan, _last_used(path, plan)) for path, plan in found]

    def _unreadable(self, plans_dir: Path, files: Sequence[PlanFile]) -> tuple[str, ...]:
        """Namen der Dateien, die ``_plan_files`` auslassen musste."""
        known = {file.path for file in files}
        paths = [path for folder in self._plans.plan_dirs(plans_dir) for path in find_files(folder, "*.json")]
        return tuple(path.name for path in paths if path not in known)

    def _names_in_titles(self, item: RetentionItem, register: Register) -> tuple[str, ...]:
        """Namen, die beim Verwürfeln von *item* in Überschriften ersetzt würden."""
        plan = item.source.plan
        return names_in_titles(plan, _books(item), _known_names(plan, register))

    # --- Ändern ------------------------------------------------------------

    def defer(self, plans_dir: Path, deferrals: Mapping[str, Deferral]) -> None:
        """Merkt sich Zurückstellungen.

        Args:
            plans_dir: Normaler Planordner.
            deferrals: Zurückstellung je Schlüssel.
        """
        record = load_record(plans_dir)
        save_record(plans_dir, replace(record, ledger=record.ledger.with_deferrals(deferrals)))

    def run(self, plans_dir: Path, keys: Sequence[str], policy: RetentionPolicy, today: date) -> int:
        """Löscht die bestätigten Einträge.

        Args:
            plans_dir: Normaler Planordner.
            keys: Schlüssel aus ``overview``.
            policy: Eingestellte Fristen.
            today: Heutiger Tag.

        Returns:
            Zahl der gelöschten Einträge.

        Raises:
            RetentionError: Ein Eintrag ist nicht (mehr) fällig; dann wird nichts gelöscht.
            FileServiceError: Eine Datei ließ sich nicht schreiben oder löschen. Frühere
                Einträge sind dann schon gelöscht, der angefangene wird beim nächsten
                Start fortgesetzt.
        """
        due = {i.key: i for i in self.overview(plans_dir, policy, today).items if i.status.state is RetentionState.DUE}
        if not set(keys) <= due.keys():
            raise RetentionError("Der Stand hat sich inzwischen geändert. Bitte die Löschfristen erneut öffnen.")
        for key in keys:
            item = due[key]
            if item.kind is RetentionKind.BACKUPS:
                self._backups.delete(item.backups)
                self._close(plans_dir, key, today)
            else:
                self._finish(plans_dir, self._prepare(plans_dir, item, policy), today)
        return len(keys)

    def resume(self, plans_dir: Path, today: date) -> int:
        """Beendet unterbrochene Löschvorgänge (s. Moduldocstring).

        Args:
            plans_dir: Normaler Planordner.
            today: Heutiger Tag.

        Returns:
            Zahl der jetzt abgeschlossenen, schon früher bestätigten Löschungen.
        """
        finished = 0
        for pending in load_record(plans_dir).pending:
            if pending.is_ready:
                self._finish(plans_dir, pending, today)
                finished += 1
                continue
            for name in pending.leftovers:
                delete_file(plans_dir / LEFTOVER_DIRNAME / name, missing_ok=True)
            record = load_record(plans_dir)
            save_record(plans_dir, replace(record, pending=_without(record.pending, pending.key)))
        return finished

    def backups_of(self, plan_path: Path) -> list[Path]:
        """Sicherungen eines Plans, der von Hand gelöscht werden soll.

        Args:
            plan_path: Plandatei.
        """
        return self._backups.of_plan_content(self._plans.load_plan(plan_path))

    def delete_backups(self, paths: Sequence[Path]) -> None:
        """Löscht Sicherungen aus ``backups_of``.

        Args:
            paths: Dateien.
        """
        self._backups.delete(paths)

    # --- Schritte ----------------------------------------------------------

    def _prepare(self, plans_dir: Path, item: RetentionItem, policy: RetentionPolicy) -> PendingDeletion:
        """Schreibt und prüft die Reste von *item*; danach darf gelöscht werden."""
        plan = item.source.plan
        contents = self._leftovers(item, self._plans.load_register(plans_dir), policy)
        files = dict(leftover_file(content) for content in contents)
        pending = PendingDeletion(
            key=item.key,
            kind=item.kind,
            file=item.source.path.relative_to(plans_dir).as_posix(),
            plan_id=plan.plan_id,
            group_id=plan.group_id,
            courses=tuple(course.label() for course in item.courses),
            leftovers=tuple(files),
        )
        self._remember(plans_dir, pending)
        for name, payload in files.items():
            write_leftover(plans_dir, name, payload)
        ready = replace(pending, is_ready=True)
        self._remember(plans_dir, ready)
        return ready

    def _leftovers(self, item: RetentionItem, register: Register, policy: RetentionPolicy) -> list:
        """Was von *item* bleiben soll; nichts bei der Archivkopie einer Übernahme, deren Noten im neuen Plan stehen."""
        plan = item.source.plan
        if policy.remainder is Remainder.NOTHING or TAKEOVER_LABEL in item.source.path.stem:
            return []
        names = _known_names(plan, register)
        used_in = SchoolYear.containing(item.source.last_used, policy.year_end)
        contents = [
            scramble_course(
                plan, book, names, shuffle=self._shuffle,
                school_year=str(book.course.term.school_year if book.course.is_assigned else used_in),
            )
            for book in _books(item)
        ]
        if item.kind is not RetentionKind.COURSE:
            contents.append(seating_template(plan))
        return [content for content in contents if content is not None]

    def _finish(self, plans_dir: Path, pending: PendingDeletion, today: date) -> None:
        """Löscht, was der Merker nennt; schon Gelöschtes stört nicht."""
        path = plans_dir / pending.file
        is_there = query.exists(path) and self._is_same_plan(path, pending)
        if pending.kind is RetentionKind.COURSE:
            if is_there:
                self._remove_courses(path, pending.courses)
            stale = [b for b in self._backups.of_plan(pending.plan_id, pending.group_id) if b.courses & set(pending.courses)]
        else:
            if is_there:
                self._plans.delete_plan(path)
            elif pending.group_id:
                self._plans.forget_group(plans_dir, pending.group_id)
            stale = self._backups.of_plan(pending.plan_id, pending.group_id)
            if pending.group_id:
                stale += self._backups.of_group_register(pending.group_id)
        self._backups.delete(backup.path for backup in stale)
        self._close(plans_dir, pending.key, today)

    def _is_same_plan(self, path: Path, pending: PendingDeletion) -> bool:
        """Ob unter *path* noch der gemeinte Plan liegt und nicht inzwischen ein anderer."""
        plan = self._plans.load_plan(path)
        return (plan.plan_id, plan.group_id) == (pending.plan_id, pending.group_id)

    def _remove_courses(self, path: Path, labels: Sequence[str]) -> None:
        """Entfernt die Notenbücher aus der Plandatei; dabei entsteht eine neue Sicherung ohne sie."""
        plan = self._plans.load_plan(path)
        gone = [course for course in sorted_courses(plan) if course.label() in labels]
        for course in gone:
            plan = remove_course(plan, course)
        if gone:
            self._plans.save_plan(plan, path)

    def _remember(self, plans_dir: Path, pending: PendingDeletion) -> None:
        """Schreibt den Merker; ein früherer zu demselben Eintrag wird ersetzt."""
        record = load_record(plans_dir)
        save_record(plans_dir, replace(record, pending=(*_without(record.pending, pending.key), pending)))

    def _close(self, plans_dir: Path, key: str, today: date) -> None:
        """Entfernt Merker und Zurückstellung und zählt die Löschung im Protokoll."""
        record = load_record(plans_dir)
        ledger = record.ledger.with_run(RetentionRun(today, APP_INFO.name, 1), [key])
        save_record(plans_dir, replace(record, ledger=ledger, pending=_without(record.pending, key)))


def _without(pending: tuple[PendingDeletion, ...], key: str) -> tuple[PendingDeletion, ...]:
    """Merker ohne den zu *key*."""
    return tuple(entry for entry in pending if entry.key != key)


def _books(item: RetentionItem) -> list:
    """Notenbücher, die mit *item* verschwinden; bei einem alten Plan sein einziges ohne Kurs."""
    books = item.source.plan.course_books
    return [b for b in books if b.course in item.courses] if item.kind is RetentionKind.COURSE else list(books)


def _known_names(plan: SeatingPlan, register: Register) -> list[str]:
    """Alle Namen, die in Überschriften ersetzt werden: aus dem Plan und dem ganzen Register."""
    persons = [*plan_names(plan).values(), *register.persons.values()]
    return [f"{name.first_name} {name.last_name} {name.nickname}" for name in persons]


def _last_used(path: Path, plan: SeatingPlan) -> date:
    """Tag der letzten Änderung laut Plan, sonst laut Datei."""
    try:
        return date.fromisoformat(plan.meta.last_modified[:10])
    except ValueError:
        return modified_on(path)
