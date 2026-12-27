"""Registerdatei: Ort, Hin- und Rückweg, Schutz vor Datenverlust (nur erfundene Namen)."""

from __future__ import annotations

import json

import pytest
from bw_gui.files import FileParseError, FileServiceError

from kartograph.core.domain.register import GroupKind, PersonName, Register, RegisterError
from kartograph.core.usecases.register_usecases import add_person, create_group
from kartograph.infrastructure.repositories.plan_backup import PlanBackupWriter
from kartograph.infrastructure.repositories.register_codec import serialize_register
from kartograph.infrastructure.repositories.register_repository import JsonRegisterRepository, register_path
from tests.conftest import make_plan_repository


@pytest.fixture
def repository(tmp_path):
    """Repository, das Sicherungsfehler laut weiterreicht."""

    def _raise(error):
        raise error

    return JsonRegisterRepository(PlanBackupWriter(tmp_path / "backups"), on_backup_error=_raise)


def _with_anna(register: Register) -> tuple[Register, str]:
    """Änderung: Klasse gr6 mit Anna; Ergebnis ist die Gruppen-ID."""
    register, group = create_group(register, "gr6", GroupKind.CLASS)
    register, _anna = add_person(register, group.group_id, PersonName("Anna", "Müller", "Änni"))
    return register, group.group_id


def test_round_trip_and_backup(repository, tmp_path):
    """Gespeichert wird im Unterordner; ein neues Lesen liefert denselben Stand."""
    plans = tmp_path / "plans"
    assert repository.load(plans) == Register()
    saved, group_id = repository.update(plans, _with_anna)
    assert register_path(plans) == plans / "Register" / "lerngruppen.json"
    assert repository.load(plans) == saved
    assert saved.group_by_id(group_id).name == "gr6"
    assert len(list((tmp_path / "backups").rglob("*.json"))) == 1


def test_register_is_no_plan(repository, tmp_path):
    """Die Planliste liest nur den Ordner selbst, nicht den Unterordner."""
    plans = tmp_path / "plans"
    repository.update(plans, _with_anna)
    assert make_plan_repository(tmp_path / "plan-backups").list_plans(plans) == []


def test_unchanged_register_is_not_written(repository, tmp_path):
    """Ohne Änderung entsteht keine Datei und kein Snapshot."""
    repository.update(tmp_path / "plans", lambda register: (register, None))
    assert not register_path(tmp_path / "plans").exists()


def test_rejected_change_leaves_the_file_alone(repository, tmp_path):
    """Lehnt die Änderung ab, bleibt der alte Stand Byte für Byte."""
    plans = tmp_path / "plans"
    repository.update(plans, _with_anna)
    before = register_path(plans).read_bytes()
    with pytest.raises(RegisterError):
        repository.update(plans, lambda register: create_group(register, "GR6", GroupKind.CLASS))
    assert register_path(plans).read_bytes() == before


def test_update_starts_from_the_file_not_from_memory(repository, tmp_path):
    """Was der zweite Rechner inzwischen schrieb, bleibt erhalten."""
    plans = tmp_path / "plans"
    repository.update(plans, _with_anna)
    other, _ = create_group(repository.load(plans), "ma1", GroupKind.COURSE_GROUP)
    register_path(plans).write_text(json.dumps(serialize_register(other)), encoding="utf-8")
    register, _ = repository.update(plans, lambda r: create_group(r, "li2", GroupKind.CLASS))
    assert [group.name for group in register.groups] == ["gr6", "ma1", "li2"]


def _broken(payload: dict, kind: str) -> object:
    """Beschädigt ein gültiges Register auf eine benannte Art."""
    if kind == "neueres Format":
        payload["format_version"] = 2
    elif kind == "kein Objekt":
        return []
    elif kind == "Name fehlt":
        payload["persons"] = {}
    elif kind == "Feld fehlt":
        del payload["groups"][0]["kind"]
    elif kind == "doppelt":
        payload["groups"].append({**payload["groups"][0], "group_id": "anders", "name": "GR6"})
    return payload


@pytest.mark.parametrize("kind", ["neueres Format", "kein Objekt", "Name fehlt", "Feld fehlt", "doppelt", "kein JSON"])
def test_damaged_file_never_counts_as_empty(repository, tmp_path, kind):
    """Sonst löschte das nächste Speichern alle Namen."""
    plans = tmp_path / "plans"
    repository.update(plans, _with_anna)
    path = register_path(plans)
    text = "{" if kind == "kein JSON" else json.dumps(_broken(json.loads(path.read_text(encoding="utf-8")), kind))
    path.write_text(text, encoding="utf-8")
    with pytest.raises(FileParseError, match="lerngruppen.json"):
        repository.update(plans, lambda register: create_group(register, "li2", GroupKind.CLASS))
    assert path.read_text(encoding="utf-8") == text


def test_backup_failure_is_reported_after_saving(tmp_path):
    """Das Register ist gespeichert; der Fehler der Sicherung wird gemeldet."""

    class _BrokenBackup:
        def write_backup(self, _path, _payload):
            raise FileServiceError("Sicherung voll")

    errors: list[FileServiceError] = []
    repository = JsonRegisterRepository(_BrokenBackup(), on_backup_error=errors.append)
    repository.update(tmp_path, _with_anna)
    assert len(repository.load(tmp_path).persons) == 1
    assert [str(error) for error in errors] == ["Sicherung voll"]
