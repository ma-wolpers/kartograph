"""Charakterisierung der Speicherstellen vor/nach der Umstellung auf ``bw_gui.files``.

Hält das Dateiformat byteweise fest (UTF-8, LF, ``indent=2``, ``ensure_ascii=False``,
kein abschließender Zeilenumbruch) und die Semantik von Umbenennen, Archivieren,
Löschen und Sicherungen. Nur synthetische Dateien unter ``tmp_path``.
"""

from __future__ import annotations

import json

import pytest
from bw_gui.files import FileServiceError

from kartograph.adapters.bootstrap.error_relay import ErrorRelay

from kartograph.core.domain.register import RegisterError
from kartograph.infrastructure.repositories.settings_repository import JsonSettingsRepository
from kartograph.infrastructure.repositories.v4.json_plan_repository_v4 import JsonSeatingPlanRepositoryV4
from kartograph.infrastructure.repositories.v4.serializer_v4 import serialize_plan
from kartograph.infrastructure.symbol_config_loader import COMPETENCE_SPEC
from kartograph.infrastructure.catalog_working_copy import load_working_copy, write_working_copy
from tests.conftest import make_old_plan, make_plan_repository


def _golden(payload) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def _make_repo(tmp_path) -> JsonSeatingPlanRepositoryV4:
    return make_plan_repository(tmp_path / "backups")


def _fail(error):
    raise AssertionError(f"unerwarteter Speicherfehler: {error}")


@pytest.fixture
def repo(tmp_path) -> JsonSeatingPlanRepositoryV4:
    return _make_repo(tmp_path)


class TestSettings:
    def test_save_writes_golden_bytes(self, tmp_path):
        path = tmp_path / "config" / "kartograph_settings.json"
        payload = {"theme": "porcelain", "plans_dir": "Pläne", "canvas_radius": 30}
        JsonSettingsRepository(path, on_save_error=_fail).save_settings(payload)
        assert path.read_bytes() == _golden(payload)

    @pytest.mark.parametrize("content", [None, b"{kaputt", b"[1, 2]"])
    def test_missing_broken_or_non_object_loads_empty(self, tmp_path, content):
        path = tmp_path / "kartograph_settings.json"
        if content is not None:
            path.write_bytes(content)
        assert JsonSettingsRepository(path, on_save_error=_fail).load_settings() == {}
        assert (path.read_bytes() if content is not None else None) == content


class TestPlanFile:
    def test_save_writes_golden_bytes_and_identical_backup(self, repo, tmp_path):
        plan = make_old_plan(name="Klasse 7ä")
        path = tmp_path / "plans" / "klasse-7a.json"
        repo.save_plan(plan, path)
        assert path.read_bytes() == _golden(serialize_plan(plan))
        backups = list((tmp_path / "backups" / "klasse-7a").glob("*.json"))
        assert len(backups) == 1
        assert backups[0].read_bytes() == path.read_bytes()

    def test_backup_rotation_keeps_newest_twenty(self, repo, tmp_path):
        path = tmp_path / "plans" / "p.json"
        for index in range(23):
            repo.save_plan(make_old_plan(name=f"Stand {index}"), path)
        names = sorted(p.name for p in (tmp_path / "backups" / "p").glob("*.json"))
        assert len(names) == 20
        newest = json.loads((tmp_path / "backups" / "p" / names[-1]).read_text(encoding="utf-8"))
        assert newest["meta"]["name"] == "Stand 22"

    def test_list_plans_creates_missing_folder(self, repo, tmp_path):
        assert repo.list_plans(tmp_path / "neu") == []
        assert (tmp_path / "neu").is_dir()


def _old_plan(repo, plans_dir, name):
    """Legt eine Plandatei im alten Format v4 (ohne Lerngruppe) an."""
    path = plans_dir / f"{name.lower().replace(' ', '-')}.json"
    repo.save_plan(make_old_plan(name=name), path)
    return path, repo.load_plan(path)


class TestRename:
    def test_rename_moves_content_with_new_name_and_backs_up_under_new_stem(self, repo, tmp_path):
        source, _plan = _old_plan(repo, tmp_path / "plans", "Alt")
        target, plan = repo.rename_plan(source, "Neu")
        assert target == tmp_path / "plans" / "neu.json"
        assert not source.exists()
        assert json.loads(target.read_text(encoding="utf-8"))["meta"]["name"] == "Neu"
        assert target.read_bytes() == _golden(serialize_plan(plan))
        assert list((tmp_path / "backups" / "neu").glob("*.json"))

    def test_rename_refuses_existing_target_and_leaves_both(self, repo, tmp_path):
        source, _ = _old_plan(repo, tmp_path / "plans", "Alt")
        other, _ = _old_plan(repo, tmp_path / "plans", "Neu")
        before = (source.read_bytes(), other.read_bytes())
        with pytest.raises(FileExistsError):
            repo.rename_plan(source, "Neu")
        assert (source.read_bytes(), other.read_bytes()) == before

    def test_rename_with_overwrite_replaces_target(self, repo, tmp_path):
        source, _ = _old_plan(repo, tmp_path / "plans", "Alt")
        other, _ = _old_plan(repo, tmp_path / "plans", "Neu")
        target, _ = repo.rename_plan(source, "Neu", overwrite=True)
        assert target == other
        assert not source.exists()
        assert json.loads(target.read_text(encoding="utf-8"))["meta"]["name"] == "Neu"

    def test_rename_to_same_file_saves_in_place(self, repo, tmp_path):
        source, _ = _old_plan(repo, tmp_path / "plans", "Alt")
        target, plan = repo.rename_plan(source, "ALT")
        assert target == source
        assert json.loads(source.read_text(encoding="utf-8"))["meta"]["name"] == "ALT"


class TestDeleteArchive:
    def test_delete_missing_raises_file_not_found(self, repo, tmp_path):
        with pytest.raises(FileNotFoundError):
            repo.delete_plan(tmp_path / "fehlt.json")

    def test_delete_removes_file(self, repo, tmp_path):
        path, _ = repo.create_new_plan(tmp_path / "plans", "Weg")
        repo.delete_plan(path)
        assert not path.exists()

    def test_archive_and_restore_refuse_existing_target(self, repo, tmp_path):
        path, _ = repo.create_new_plan(tmp_path / "plans", "P")
        archived = repo.archive_plan(path)
        _old_plan(repo, tmp_path / "plans", "P")
        with pytest.raises(FileExistsError):
            repo.restore_plan(archived)
        assert archived.exists()


class TestCatalogWorkingCopy:
    def test_write_golden_bytes(self, tmp_path):
        path = tmp_path / "competences.json"
        payload = {"competences": [{"id": "x.y", "name": "Größe"}], "known_builtin_competences": ["x.y"]}
        write_working_copy(path, payload, COMPETENCE_SPEC)
        assert path.read_bytes() == _golden(payload)

    def test_broken_file_is_reset_with_warning(self, tmp_path):
        path = tmp_path / "competences.json"
        path.write_bytes(b"{kaputt")
        copy = load_working_copy(path, COMPETENCE_SPEC)
        assert copy.warnings and "ungültig" in copy.warnings[0]
        assert isinstance(json.loads(path.read_text(encoding="utf-8")), dict)

    def test_missing_file_is_created_from_defaults(self, tmp_path):
        path = tmp_path / "sub" / "competences.json"
        copy = load_working_copy(path, COMPETENCE_SPEC)
        assert copy.warnings == []
        assert path.is_file()


class TestVisibleFailures:
    """Neue Regeln: Fehler werden gemeldet statt verschluckt (bw-gui 45, Nutzerentscheidung 2026-12-14)."""

    def test_failed_backup_is_reported_and_plan_still_saved(self, tmp_path):
        blocker = tmp_path / "backups"
        blocker.write_text("keine Ordner", encoding="utf-8")
        errors = []
        repo = make_plan_repository(blocker, on_backup_error=errors.append)
        path = tmp_path / "plans" / "p.json"
        repo.save_plan(make_old_plan(name="P"), path)
        assert path.is_file()
        assert len(errors) == 1 and isinstance(errors[0], FileServiceError)

    def test_failed_periodic_snapshot_is_reported(self, tmp_path):
        blocker = tmp_path / "backups"
        blocker.write_text("keine Ordner", encoding="utf-8")
        errors = []
        repo = make_plan_repository(blocker, on_backup_error=errors.append)
        repo.backup_plan_snapshot(make_old_plan(), tmp_path / "p.json")
        assert len(errors) == 1

    def test_failed_settings_save_is_reported_and_returns_false(self, tmp_path):
        target = tmp_path / "kartograph_settings.json"
        target.mkdir()
        errors = []
        saved = JsonSettingsRepository(target, on_save_error=errors.append).save_settings({"theme": "x"})
        assert saved is False
        assert len(errors) == 1 and isinstance(errors[0], FileServiceError)

    def test_new_plan_name_taken_uses_the_create_naming_rule(self, repo, tmp_path):
        plans = tmp_path / "plans"
        assert not repo.new_plan_name_taken(plans, "Klasse 5a")
        repo.create_new_plan(plans, "Klasse 5a")
        assert repo.new_plan_name_taken(plans, "  klasse 5A ")
        with pytest.raises(RegisterError):
            repo.create_new_plan(plans, " ")

    def test_create_with_overwrite_replaces_existing_plan(self, repo, tmp_path):
        plans = tmp_path / "plans"
        first, plan = repo.create_new_plan(plans, "Klasse")
        second, replacement = repo.create_new_plan(plans, "Klasse", overwrite=True)
        assert second == first
        assert json.loads(first.read_text(encoding="utf-8"))["plan_id"] == replacement.plan_id != plan.plan_id


class TestErrorRelay:
    def test_errors_before_binding_are_replayed_in_order(self):
        relay = ErrorRelay("Test")
        relay(ValueError("a"))
        relay(ValueError("b"))
        seen = []
        relay.bind(seen.append)
        relay(ValueError("c"))
        assert [str(e) for e in seen] == ["a", "b", "c"]
