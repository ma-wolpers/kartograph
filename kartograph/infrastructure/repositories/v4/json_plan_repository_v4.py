"""JSON-basiertes Repository für Sitzplandateien (Formate v4 und v5).

Ein Plan mit Lerngruppe (``group_id``) wird im Format v5 gespeichert, jeder andere
weiter in v4. Bei v5 kommen die Namen aus dem Register und gehen dorthin zurück
(``plan_register_sync``); in der Plandatei stehen keine.
``last_modified`` wird beim Speichern automatisch aktualisiert.

Alle Dateizugriffe laufen über ``bw_gui.files`` (Prinzip F): Plandateien werden
atomar geschrieben, Umbenennen/Archivieren sind echte Verschiebungen ohne
stilles Überschreiben. Ein Sicherungsfehler nach erfolgreichem Speichern bricht
nichts ab, wird aber über ``on_backup_error`` gemeldet (bw-gui-Entscheidung 45).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from functools import cache
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from bw_gui.files import (
    FileServiceError,
    OnExisting,
    atomic_write_json,
    delete_file,
    ensure_dir,
    find_files,
    move,
    query,
    read_json,
    read_json_or_default,
)

from kartograph.core.domain.models_v4 import (
    Classroom,
    PlanMeta,
    SeatingPlan,
    TeacherSeat,
)
from kartograph.core.domain.plan_names import plan_names
from kartograph.core.domain.register import GroupKind, LearningGroup, Register
from kartograph.infrastructure.repositories.plan_backup import PlanBackupWriter
from kartograph.infrastructure.repositories.plan_groups import PlanGroups
from kartograph.infrastructure.repositories.plan_register_sync import PlanRegisterSync
from kartograph.infrastructure.repositories.plan_takeover import PlanTakeover
from kartograph.infrastructure.repositories.v4.grade_store_codec import has_legacy_session_grades
from kartograph.infrastructure.repositories.v4.deserializer_v4 import (
    deserialize_plan,
    deserialize_snapshot_load_issues,
)
from kartograph.infrastructure.repositories.v4.serializer_v4 import serialize_plan
from kartograph.infrastructure.repositories.v4.snapshot_load_issue import SnapshotLoadIssue
from kartograph.infrastructure.repositories.v5.plan_codec_v5 import (
    PLAN_FORMAT_V5,
    deserialize_plan_v5,
    serialize_plan_v5,
)


LEGACY_GRADES_BACKUP_LABEL = "vor-notenumstellung"


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _serialize(plan: SeatingPlan) -> dict:
    """Inhalt der Plandatei: v5 für Pläne mit Lerngruppe, sonst v4."""
    return serialize_plan_v5(plan) if plan.group_id else serialize_plan(plan)


class JsonSeatingPlanRepositoryV4:
    """Liest und schreibt Sitzpläne (v4 und v5) als JSON-Dateien auf der Festplatte.

    Beim Speichern wird ``plan.meta.last_modified`` auf den aktuellen UTC-Zeitstempel
    gesetzt und anschließend automatisch ein Backup-Snapshot angelegt.
    """

    ARCHIVE_DIRNAME = "ALT"

    def __init__(
        self,
        backup: PlanBackupWriter,
        names: PlanRegisterSync,
        *,
        on_backup_error: Callable[[FileServiceError], None],
    ) -> None:
        """Verdrahtet Sicherung und Fehlermeldung.

        Args:
            backup: Schreibt Snapshots und Originalsicherungen.
            names: Holt und überträgt die Namen der Pläne im Format v5.
            on_backup_error: Pflicht (keine stille Voreinstellung): erhält jeden
                Fehler eines Snapshots nach erfolgreichem Speichern. Die Plandatei
                ist dann bereits geschrieben; die GUI meldet den Fehler in der
                Statuszeile, das Log hält ihn fest.
        """
        self._backup = backup
        self._names = names
        self._groups = PlanGroups(names, plan_dirs=self.plan_dirs)
        self._takeover = PlanTakeover(
            backup, self._groups, archive_dir=self._archive_dir, file_stem=self._slugify,
            save_plan=self.save_plan, load_plan=self.load_plan,
        )
        self._on_backup_error = on_backup_error

    def _archive_dir(self, plans_dir: Path) -> Path:
        """Liefert den Archiv-Unterordner von *plans_dir*.

        Einzige Stelle, die den Archivpfad aus ``plans_dir`` bildet — ``archive_plan``
        und ``restore_plan`` vergleichen ihre Pfadverträge ausschließlich gegen das
        Ergebnis dieser Methode, damit ``ARCHIVE_DIRNAME`` die einzige Quelle der
        Wahrheit für den Ordnernamen bleibt.

        Args:
            plans_dir: Normaler Plan-Ordner.

        Returns:
            ``plans_dir / ARCHIVE_DIRNAME``.
        """
        return plans_dir / self.ARCHIVE_DIRNAME

    def plan_dirs(self, plans_dir: Path) -> tuple[Path, ...]:
        """Alle Ordner mit Plandateien zu *plans_dir*: er selbst und sein Archiv.

        Args:
            plans_dir: Normaler Planordner.
        """
        return plans_dir, self._archive_dir(plans_dir)

    def _plans_dir_of(self, plan_path: Path) -> Path:
        """Normaler Planordner zu *plan_path*, auch für eine archivierte Datei (dort liegt das Register).

        Args:
            plan_path: Plandatei im Planordner oder in dessen Archiv.
        """
        parent = plan_path.parent
        return parent.parent if parent.name == self.ARCHIVE_DIRNAME else parent

    # ------------------------------------------------------------------
    # Lesen
    # ------------------------------------------------------------------

    def list_plans(self, plans_dir: Path) -> list[tuple[Path, SeatingPlan]]:
        """Gibt alle gültigen v4-Pläne im Verzeichnis zurück.

        Dateien, die nicht geladen werden können (falsches Format, Fehler),
        werden still übersprungen.

        Args:
            plans_dir: Verzeichnis mit ``*.json``-Plandateien.

        Returns:
            Liste von (Pfad, Plan)-Tupeln, alphabetisch nach Dateiname sortiert.
        """
        ensure_dir(plans_dir)
        return self._load_all(plans_dir, plans_dir)

    def _load_all(self, directory: Path, plans_dir: Path) -> list[tuple[Path, SeatingPlan]]:
        """Lädt alle lesbaren Pläne aus *directory*; das Register wird dabei höchstens einmal gelesen.

        Args:
            directory: Planordner oder Archiv; fehlt er, ist die Liste leer.
            plans_dir: Normaler Planordner, in dem das Register liegt.
        """
        register = cache(lambda: self._names.load_register(plans_dir))
        plans: list[tuple[Path, SeatingPlan]] = []
        for path in find_files(directory, "*.json"):
            try:
                plans.append((path, self._read_plan(path, register)))
            except Exception:
                continue
        return plans

    def list_archived_plans(self, plans_dir: Path) -> list[tuple[Path, SeatingPlan]]:
        """Gibt alle archivierten v4-Pläne im ``ALT``-Unterordner von *plans_dir* zurück.

        Spiegelt ``list_plans()`` (gleiches Skip-Verhalten bei kaputten Dateien,
        gleiche alphabetische Sortierung nach Dateiname), liest aber aus dem
        Archiv-Unterordner. Anders als ``list_plans()`` legt diese Methode den
        Ordner nicht an — ein fehlendes Archiv bedeutet schlicht "noch nichts
        archiviert", kein Fehlerzustand.

        Args:
            plans_dir: Normaler Plan-Ordner (nicht der Archivordner selbst).

        Returns:
            Liste von (Pfad, Plan)-Tupeln aus dem Archiv, alphabetisch nach
            Dateiname sortiert; ``[]``, wenn kein Archiv-Unterordner existiert.
        """
        return self._load_all(self._archive_dir(plans_dir), plans_dir)

    def load_register(self, plans_dir: Path) -> Register:
        """Liest Personen und Lerngruppen zu *plans_dir* (nur lesen; geändert wird über die Pläne).

        Args:
            plans_dir: Normaler Planordner.

        Raises:
            FileServiceError: Das Register ist nicht lesbar oder beschädigt. ``list_plans``
                lässt dann alle Pläne im Format v5 weg; wer die Liste zeigt, muss das melden.
        """
        return self._names.load_register(plans_dir)

    def load_plan(self, plan_path: Path) -> SeatingPlan:
        """Lädt und deserialisiert einen Plan aus *plan_path*, ohne ihn zu öffnen (s. ``open_plan``).

        Args:
            plan_path: Pfad zur JSON-Plandatei.

        Returns:
            Deserialisierter ``SeatingPlan``; bei v5 mit den Namen aus dem Register.

        Raises:
            ValueError: Bei strukturellen Fehlern.
            FileServiceError: Datei fehlt, ist nicht lesbar oder kein gültiges
                JSON (``FileParseError``); die Meldung nennt die Datei.
        """
        return self._read_plan(plan_path, lambda: self._names.load_register(self._plans_dir_of(plan_path)))

    def open_plan(self, plan_path: Path) -> SeatingPlan:
        """Lädt einen Plan zum Bearbeiten und merkt sich seine Namen als Vergleichsstand.

        Beim Speichern geht nur ins Register, was seitdem geändert wurde. Alles,
        was einen Plan nur liest (Planliste, Umbenennen), nimmt ``load_plan``.

        Args:
            plan_path: Pfad zur JSON-Plandatei.

        Returns:
            Wie ``load_plan``; dieselben Ausnahmen.
        """
        plan = self.load_plan(plan_path)
        self._names.remember(plan)
        return plan

    def _read_plan(self, plan_path: Path, register: Callable[[], Register]) -> SeatingPlan:
        """Liest eine Plandatei im Format v4 oder v5.

        Args:
            plan_path: Pfad zur JSON-Plandatei.
            register: Liefert das Register; nur für v5 aufgerufen.
        """
        payload = read_json(plan_path)
        version = payload.get("format_version")
        if version == PLAN_FORMAT_V5:
            return deserialize_plan_v5(payload, register(), fallback_name=plan_path.stem)
        if version != 4:
            raise ValueError(f"{plan_path.name}: format_version muss 4 oder 5 sein (gefunden: {version!r})")
        return deserialize_plan(payload)

    def load_snapshot_load_issues(self, plan_path: Path) -> dict[str, list[SnapshotLoadIssue]]:
        """Ermittelt Snapshot-Deserialisierungs-Hinweise für *plan_path*, gruppiert nach ``snapshot_id``.

        Bewusst getrennt von ``load_plan()`` (Architekturkompromiss, s.
        ``docs/DEVELOPMENT_LOG.md``): *Vorteil* -- der ``SeatingPlanRepository``-
        Port (``load_plan(...) -> SeatingPlan``) bleibt unverändert, keiner
        der zahlreichen ``plan_repository.load_plan()``-Aufrufer muss
        angepasst werden. *Nachteil* -- dieselbe JSON-Datei kann bei Bedarf
        zweimal gelesen werden. Für eine kleine Datei und einen seltenen,
        ausschließlich beim Restore-Klick benutzerausgelösten Aufruf (bewusst
        kein Cache, s. ``_mixin_snapshots.py``) ist das akzeptabel.

        Args:
            plan_path: Pfad zur JSON-Plandatei.

        Returns:
            Dict von ``snapshot_id`` auf die Liste ihrer Lade-Hinweise; leer,
            wenn die Datei nicht gelesen werden kann oder keine Hinweise anfallen.
        """
        payload = read_json_or_default(plan_path, None, tolerate={"missing", "unreadable", "invalid"})
        if payload is None:
            return {}
        return deserialize_snapshot_load_issues(payload)

    # ------------------------------------------------------------------
    # Schreiben
    # ------------------------------------------------------------------

    def save_plan(self, plan: SeatingPlan, plan_path: Path) -> None:
        """Serialisiert *plan*, setzt ``last_modified``, schreibt atomar und sichert.

        Args:
            plan: Zu speichernder Sitzplan.
            plan_path: Zieldatei.

        Raises:
            RegisterError: Ein Name wurde geändert, aber die Lerngruppe steht nicht
                mehr im Register. Die Plandatei bleibt dann unverändert.
            FileServiceError: Register oder Plandatei (oder die nötige Originalsicherung
                vor der Notenumstellung) konnte nicht geschrieben werden. Ein
                Fehler des Snapshots danach geht an ``on_backup_error``.
        """
        payload = self._write_plan(plan, plan_path)
        self._write_backup(plan_path, payload)

    def _write_plan(self, plan: SeatingPlan, plan_path: Path) -> dict:
        """Schreibt *plan* atomar nach *plan_path* (ohne Snapshot) und gibt den Inhalt zurück.

        Args:
            plan: Zu speichernder Sitzplan (``last_modified`` wird gesetzt).
            plan_path: Zieldatei.

        Returns:
            Das geschriebene JSON-Dict (für den Snapshot).
        """
        plan.meta.last_modified = _now_iso()
        payload = _serialize(plan)
        if plan.group_id:  # zuerst das Register: ein Abbruch danach verliert keinen Namen
            self._names.transfer(plan, self._plans_dir_of(plan_path))
        self._keep_legacy_grades_original(plan_path)
        atomic_write_json(plan_path, payload)
        return payload

    def _write_backup(self, plan_path: Path, payload: dict) -> None:
        """Schreibt den Snapshot zu *plan_path*; ein Fehler geht an ``on_backup_error``.

        Args:
            plan_path: Plandatei, zu der der Snapshot gehört.
            payload: Ihr Inhalt.
        """
        try:
            self._backup.write_backup(plan_path, payload)
        except FileServiceError as error:
            self._on_backup_error(error)

    def _keep_legacy_grades_original(self, plan_path: Path) -> None:
        """Sichert eine Plandatei im alten Notenformat, bevor sie erstmals überschrieben wird.

        Nach der Umstellung enthält die Datei keine Altnoten mehr, die Prüfung
        ändert dann nichts mehr. Schlägt die Sicherung fehl, bricht das Speichern
        ab: Ohne sie ginge das Datum jeder Altnote unwiederbringlich verloren.

        Args:
            plan_path: Datei, die gleich überschrieben oder entfernt wird.

        Raises:
            FileServiceError: Die Datei ist nicht lesbar oder die Sicherung scheiterte.
        """
        payload = read_json_or_default(plan_path, None, tolerate={"missing", "invalid"})
        if payload is not None and has_legacy_session_grades(payload):
            self._backup.keep_original(plan_path, LEGACY_GRADES_BACKUP_LABEL)

    def backup_plan_snapshot(self, plan: SeatingPlan, plan_path: Path) -> None:
        """Erstellt einen Backup-Snapshot, ohne die Hauptdatei zu ändern.

        Args:
            plan: Sitzplan, dessen aktueller Stand gesichert wird.
            plan_path: Pfad der zugehörigen Plandatei (bestimmt das Backup-Ziel).
        """
        self._write_backup(plan_path, _serialize(plan))

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def create_new_plan(
        self, plans_dir: Path, plan_name: str, overwrite: bool = False, *, kind: GroupKind = GroupKind.CLASS
    ) -> tuple[Path, SeatingPlan]:
        """Legt eine Lerngruppe im Register und ihren leeren Sitzplan (v5) an.

        Eine Lerngruppe, die schon ohne Plan im Register steht, bekommt den Plan;
        ihre Mitglieder sind dann noch ohne Platz.

        Args:
            plans_dir: Zielverzeichnis.
            plan_name: Name der Lerngruppe; wird normalisiert (``stammbuch``).
            overwrite: Überschreibt eine bestehende Datei, wenn True.

        Returns:
            Tupel aus (Pfad, erstellter Plan).

        Raises:
            FileExistsError: Wenn die Datei bereits existiert und *overwrite* False ist.
            RegisterError: Der Name ist unbrauchbar, oder die Lerngruppe hat schon
                anderswo (z. B. im Archiv) einen Plan.
        """
        ensure_dir(plans_dir)
        plan_path = self._new_plan_path(plans_dir, plan_name)
        if query.exists(plan_path) and not overwrite:
            raise FileExistsError(f"Plandatei existiert bereits: {plan_path.name}")
        group = self._groups.claim(plans_dir, plan_path, plan_name, kind)
        now = _now_iso()
        plan = SeatingPlan(
            format_version=PLAN_FORMAT_V5,
            plan_id=uuid.uuid4().hex,
            meta=PlanMeta(name=group.name, created_at=now, last_modified=now),
            classroom=Classroom(teacher_seat=TeacherSeat(x=0, y=0)),
            group_id=group.group_id,
        )
        self.save_plan(plan, plan_path)
        return plan_path, self.open_plan(plan_path)

    def rename_plan(
        self, source_path: Path, new_name: str, overwrite: bool = False
    ) -> tuple[Path, SeatingPlan]:
        """Benennt einen Plan um und verschiebt ggf. die Datei.

        Bei einem Plan mit Lerngruppe (v5) wird die Lerngruppe im Register
        umbenannt; ihr Name steht nicht in der Datei.

        Args:
            source_path: Aktuelle Plandatei.
            new_name: Neuer Anzeigename; leer behält den bisherigen Namen.
            overwrite: Überschreibt eine Zieldatei, wenn True.

        Returns:
            Tupel aus (neuem Pfad, umbenanntem Plan).

        Ablauf bei neuem Dateinamen: Der neue Inhalt wird zuerst atomar in die
        bisherige Datei geschrieben, dann wird die Datei verschoben (ohne
        Überschreiben, außer mit *overwrite*). Es gibt also nie zwei Dateien
        desselben Plans; der Snapshot landet unter dem neuen Namen.

        GRENZE: Scheitert das Verschieben (Ziel inzwischen angelegt, gesperrt),
        trägt die alte Datei schon den neuen Anzeigenamen; der Plan bleibt
        vollständig, nur Datei- und Anzeigename weichen bis zum nächsten
        Umbenennen voneinander ab.

        Raises:
            FileExistsError: Wenn die Zieldatei existiert und *overwrite* False ist.
            RegisterError: Der neue Name ist unbrauchbar oder vergeben.
            FileServiceError: Schreiben oder Verschieben scheiterte.
        """
        plan = self.load_plan(source_path)
        target_name = new_name.strip() or plan.meta.name
        target_path = source_path.with_name(f"{self._slugify(target_name)}.json")
        if target_path != source_path and query.exists(target_path) and not overwrite:
            raise FileExistsError(f"Plandatei existiert bereits: {target_path.name}")
        if plan.group_id:
            self._groups.rename(self._plans_dir_of(source_path), source_path, target_path, target_name)
            if target_path != source_path:
                move(source_path, target_path, on_existing=OnExisting.REPLACE if overwrite else OnExisting.REFUSE)
            return target_path, self.load_plan(target_path)

        plan.meta.name = target_name
        replaced_group = self._groups.group_id_of(target_path) if target_path != source_path else ""
        if target_path == source_path:
            self.save_plan(plan, source_path)
            return source_path, plan

        payload = self._write_plan(plan, source_path)
        move(source_path, target_path, on_existing=OnExisting.REPLACE if overwrite else OnExisting.REFUSE)
        self._write_backup(target_path, payload)
        self._groups.forget(self._plans_dir_of(target_path), replaced_group)
        return target_path, plan

    def delete_plan(self, plan_path: Path) -> None:
        """Löscht die Plandatei und ihre Lerngruppe samt Personen, die in keiner anderen stehen.

        Args:
            plan_path: Pfad der zu löschenden Plandatei.

        Raises:
            FileNotFoundError: Wenn die Datei nicht existiert.
        """
        if not query.exists(plan_path):
            raise FileNotFoundError(f"Plandatei nicht gefunden: {plan_path.name}")
        group_id = self._groups.group_id_of(plan_path)
        delete_file(plan_path)
        self._groups.forget(self._plans_dir_of(plan_path), group_id)

    def forget_group(self, plans_dir: Path, group_id: str) -> None:
        """Entfernt eine Lerngruppe ohne Plandatei, z. B. nach einem unterbrochenen Löschen.

        Args:
            plans_dir: Normaler Planordner.
            group_id: ID der Lerngruppe; hat sie noch einen Plan, bleibt sie.
        """
        self._groups.forget(plans_dir, group_id)

    def learning_group(self, plan_path: Path) -> LearningGroup | None:
        """Lerngruppe des Plans, wie sie im Register steht; ``None`` bei Format v4.

        Wer einen Plan löscht und das rückgängig machen können will, merkt sie sich vorher.

        Args:
            plan_path: Plandatei.
        """
        return self._groups.group_of(self._plans_dir_of(plan_path), plan_path)

    def group_plan_path(self, plans_dir: Path, group_name: str) -> Path | None:
        """Plandatei der Lerngruppe *group_name*; ``None``, wenn sie keine hat oder nicht existiert.

        Args:
            plans_dir: Normaler Planordner.
            group_name: Name der Lerngruppe, Schreibweise wie eingegeben.

        Raises:
            RegisterError: Ihr Plan liegt im Archiv.
            ValueError: Der Name ist unbrauchbar.
        """
        return self._groups.plan_path(plans_dir, group_name)

    def store_takeover(
        self, source_path: Path, plan: SeatingPlan, *, target_path: Path | None, group_name: str, kind: GroupKind
    ) -> Path:
        """Speichert einen übernommenen Plan und archiviert den alten (s. ``PlanTakeover.store``)."""
        return self._takeover.store(source_path, plan, target_path=target_path, group_name=group_name, kind=kind)

    def recreate_plan(self, plan: SeatingPlan, plan_path: Path, group: LearningGroup | None) -> None:
        """Legt einen gelöschten Plan samt Lerngruppe wieder an (Gegenstück zu ``delete_plan``).

        Args:
            plan: Plan, wie er vor dem Löschen geladen wurde.
            plan_path: Bisherige Plandatei; darf nicht (wieder) belegt sein.
            group: Ergebnis von ``learning_group`` vor dem Löschen.

        Raises:
            RegisterError: Der Name der Lerngruppe ist inzwischen vergeben.
        """
        if group is not None:
            self._groups.restore(self._plans_dir_of(plan_path), group, plan_names(plan))
        self.save_plan(plan, plan_path)

    def archive_plan(self, plan_path: Path) -> Path:
        """Verschiebt *plan_path* in den ``ALT``-Archiv-Unterordner desselben Plan-Ordners.

        Reines Verschieben (``bw_gui.files.move``, nie überschreibend) — der Planinhalt (``plan_id``,
        ``last_modified``, alle Felder) bleibt dabei unverändert; es wird kein
        ``save_plan()`` aufgerufen.

        Args:
            plan_path: Pfad der zu archivierenden Plandatei; muss im normalen
                Plan-Ordner liegen (nicht bereits im Archiv).

        Returns:
            Neuer Pfad der Datei im Archiv-Unterordner.

        Raises:
            ValueError: Wenn *plan_path* bereits im Archiv-Unterordner liegt.
            FileNotFoundError: Wenn *plan_path* nicht existiert.
            FileExistsError: Wenn im Archiv bereits eine Datei mit demselben
                Namen liegt.
        """
        if plan_path.parent.name == self.ARCHIVE_DIRNAME:
            raise ValueError(f"Plan liegt bereits im Archiv: {plan_path.name}")
        if not query.exists(plan_path):
            raise FileNotFoundError(f"Plandatei nicht gefunden: {plan_path.name}")

        target_path = self._archive_dir(plan_path.parent) / plan_path.name
        if query.exists(target_path):
            raise FileExistsError(f"Im Archiv liegt bereits eine Datei mit diesem Namen: {target_path.name}")

        move(plan_path, target_path)
        return target_path

    def restore_plan(self, plan_path: Path) -> Path:
        """Verschiebt den archivierten Plan *plan_path* zurück in den normalen Plan-Ordner.

        Gegenstück zu ``archive_plan()``; ebenfalls ein reines Verschieben
        ohne Inhaltsänderung.

        Args:
            plan_path: Pfad der archivierten Plandatei; muss direkt im
                ``ALT``-Unterordner liegen.

        Returns:
            Neuer Pfad der Datei im übergeordneten Plan-Ordner.

        Raises:
            ValueError: Wenn *plan_path* nicht direkt im Archiv-Unterordner liegt.
            FileNotFoundError: Wenn *plan_path* nicht existiert.
            FileExistsError: Wenn im Plan-Ordner bereits eine Datei mit demselben
                Namen liegt.
        """
        plans_dir = plan_path.parent.parent
        if self._archive_dir(plans_dir) != plan_path.parent:
            raise ValueError(f"Plan liegt nicht im Archiv: {plan_path.name}")
        if not query.exists(plan_path):
            raise FileNotFoundError(f"Plandatei nicht gefunden: {plan_path.name}")

        target_path = plans_dir / plan_path.name
        if query.exists(target_path):
            raise FileExistsError(f"Es existiert bereits ein Plan mit diesem Namen: {target_path.name}")

        move(plan_path, target_path)
        return target_path

    def duplicate_plan(
        self, source_path: Path, target_name: str, overwrite: bool = False
    ) -> tuple[Path, SeatingPlan]:
        """Dupliziert einen Plan unter einem neuen Namen mit neuer ``plan_id``.

        Bei Format v5 entsteht eine zweite Lerngruppe mit denselben Personen.

        Args:
            source_path: Quelldatei.
            target_name: Anzeigename des Duplikats; leer übernimmt Quellnamen.
            overwrite: Überschreibt eine bestehende Zieldatei, wenn True.

        Returns:
            Tupel aus (Pfad der neuen Datei, duplizierter Plan).

        Raises:
            FileExistsError: Wenn die Zieldatei existiert und *overwrite* False ist.
        """
        source = self.load_plan(source_path)
        clone = deepcopy(source)
        clone.plan_id = uuid.uuid4().hex
        clone.meta.name = target_name.strip() or source.meta.name
        target_path = source_path.with_name(f"{self._slugify(clone.meta.name)}.json")
        if query.exists(target_path) and not overwrite:
            raise FileExistsError(f"Plandatei existiert bereits: {target_path.name}")
        replaced_group = self._groups.group_id_of(target_path)
        if source.group_id:
            plans_dir = self._plans_dir_of(source_path)
            group = self._groups.copy(plans_dir, source_path, target_path, clone.meta.name)
            clone.group_id, clone.meta.name = group.group_id, group.name
        self.save_plan(clone, target_path)
        self._groups.forget(self._plans_dir_of(target_path), replaced_group)
        return target_path, clone

    def new_plan_name_taken(self, plans_dir: Path, name: str) -> bool:
        """Prüft, ob ein neuer Plan namens *name* in *plans_dir* eine vorhandene Datei träfe.

        Reine Lesefunktion für die Rückfrage vor ``create_new_plan`` (gleiche
        Namensregel).

        Args:
            plans_dir: Plan-Ordner, in dem der neue Plan entstünde.
            name: Gewünschter Anzeigename.

        Returns:
            True, wenn die Zieldatei bereits existiert.
        """
        return query.exists(self._new_plan_path(plans_dir, name))

    def _new_plan_path(self, plans_dir: Path, plan_name: str) -> Path:
        """Zieldatei eines neuen Plans (einzige Namensregel für „Neu“).

        Args:
            plans_dir: Plan-Ordner.
            plan_name: Gewünschter Name der Lerngruppe.
        """
        return plans_dir / f"{self._slugify(plan_name)}.json"

    def plan_name_taken(self, source_path: Path, name: str) -> bool:
        """Prüft, ob *name* bereits eine andere Plandatei neben *source_path* belegt.

        Reine Lesefunktion für Konflikt-Vorabprüfungen (z. B. vor ``duplicate_plan``/
        ``rename_plan``), löst selbst keine Mutation aus.

        Args:
            source_path: Plandatei, neben der der Zielname geprüft wird.
            name: Zu prüfender Anzeigename.

        Returns:
            True, wenn eine andere Datei mit dem aus *name* abgeleiteten
            Dateinamen bereits existiert.
        """
        target_path = source_path.with_name(f"{self._slugify(name)}.json")
        return target_path != source_path and query.exists(target_path)

    # ------------------------------------------------------------------
    # Intern
    # ------------------------------------------------------------------

    def _slugify(self, text: str) -> str:
        clean = "".join(c.lower() if c.isalnum() else "-" for c in text.strip())
        clean = "-".join(chunk for chunk in clean.split("-") if chunk)
        return clean or "sitzplan"
