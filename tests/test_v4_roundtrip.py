"""Roundtrip-Test: SeatingPlan → serialize → JSON → deserialize → vergleichen."""

import json

import pytest

from kartograph.core.domain.models_v4 import (
    CustomSymbolDefinition,
    GradeColumn,
    GradeWeighting,
    GroupSeat,
    PaletteEntry,
    Session,
    SessionEntry,
    TableGroup,
)
from kartograph.core.domain.grade_scale import SCALE_POINTS_0_15, SCALE_SCHOOL_1_6
from kartograph.core.domain.student_id import StudentId
from kartograph.infrastructure.repositories.v4.deserializer_v4 import deserialize_plan
from kartograph.infrastructure.repositories.v4.serializer_v4 import serialize_plan
from kartograph.core.domain.plan_course import UNASSIGNED_COURSE
from tests.conftest import make_old_plan, make_student


def _roundtrip(plan):
    payload = serialize_plan(plan)
    json_str = json.dumps(payload, ensure_ascii=False)
    payload2 = json.loads(json_str)
    return deserialize_plan(payload2)


@pytest.fixture
def plan():
    """Leerer Plan im alten Format (überschreibt die gemeinsame Fixture im heutigen Format)."""
    return make_old_plan()


@pytest.fixture
def plan_with_anna(anna_id):
    """Alter Plan mit einer Person (überschreibt die gemeinsame Fixture)."""
    return make_old_plan(students=[make_student(student_id=anna_id)])


class TestBasicRoundtrip:
    def test_empty_plan_roundtrip(self, plan):
        restored = _roundtrip(plan)
        assert restored.format_version == 4
        assert restored.meta.name == "Testplan"
        assert restored.classroom.teacher_seat.x == 0

    def test_student_preserved(self, anna_id, plan_with_anna):
        restored = _roundtrip(plan_with_anna)
        s = restored.student_by_id(anna_id)
        assert s is not None
        assert s.first_name == "Anna"
        assert s.last_name == "Müller"
        assert s.seat.x == 1

    def test_student_id_preserved(self, anna_id, plan_with_anna):
        restored = _roundtrip(plan_with_anna)
        assert restored.student_by_id(anna_id) is not None

    def test_diagnostic_symbols_preserved(self):
        sid = StudentId.new()
        s = make_student(student_id=sid)
        s.diagnostic.symbols = {"Laptop": 2}
        plan = make_old_plan(students=[s])
        restored = _roundtrip(plan)
        assert restored.student_by_id(sid).diagnostic.symbols == {"Laptop": 2}

    def test_color_tags_preserved(self):
        sid = StudentId.new()
        s = make_student(student_id=sid)
        s.diagnostic.color_tags = ["gelb", "rot"]
        plan = make_old_plan(students=[s])
        restored = _roundtrip(plan)
        assert restored.student_by_id(sid).diagnostic.color_tags == ["gelb", "rot"]

    def test_notes_preserved(self):
        sid = StudentId.new()
        s = make_student(student_id=sid)
        s.diagnostic.notes = ["Zeitzuschlag 25 %", "Nutzung Laptop"]
        plan = make_old_plan(students=[s])
        restored = _roundtrip(plan)
        assert restored.student_by_id(sid).diagnostic.notes == ["Zeitzuschlag 25 %", "Nutzung Laptop"]

    def test_notes_default_empty_when_missing_in_json(self):
        """Abwärtskompatibilität: v4-Pläne von vor dieser Erweiterung haben kein 'notes'-Feld."""
        sid = StudentId.new()
        plan = make_old_plan(students=[make_student(student_id=sid)])
        payload = serialize_plan(plan)
        del payload["classroom"]["students"][0]["diagnostic"]["notes"]
        restored = deserialize_plan(payload)
        assert restored.student_by_id(sid).diagnostic.notes == []

    def test_legacy_accommodations_key_is_read_as_notes(self):
        """Altpläne speichern die Notizen unter 'accommodations' (Feld hieß "Nachteilsausgleiche")."""
        sid = StudentId.new()
        plan = make_old_plan(students=[make_student(student_id=sid)])
        payload = serialize_plan(plan)
        diagnostic = payload["classroom"]["students"][0]["diagnostic"]
        del diagnostic["notes"]
        diagnostic["accommodations"] = [" Zeitzuschlag 25 % ", ""]
        restored = deserialize_plan(payload)
        assert restored.student_by_id(sid).diagnostic.notes == ["Zeitzuschlag 25 %"]
        assert "accommodations" not in serialize_plan(restored)["classroom"]["students"][0]["diagnostic"]

    def test_nickname_preserved(self):
        sid = StudentId.new()
        s = make_student(student_id=sid, first_name="Alexander", nickname="Alex")
        plan = make_old_plan(students=[s])
        restored = _roundtrip(plan)
        restored_student = restored.student_by_id(sid)
        assert restored_student.nickname == "Alex"
        assert restored_student.first_name_official == "Alexander"
        assert restored_student.first_name == "Alex"

    def test_nickname_default_empty_when_missing_in_json(self):
        """Abwärtskompatibilität: Pläne von vor der Spitzname-Erweiterung haben kein 'nickname'-Feld."""
        sid = StudentId.new()
        plan = make_old_plan(students=[make_student(student_id=sid, first_name="Anna")])
        payload = serialize_plan(plan)
        del payload["classroom"]["students"][0]["nickname"]
        restored = deserialize_plan(payload)
        s = restored.student_by_id(sid)
        assert s.nickname == ""
        assert s.first_name == "Anna"


class TestTableGroupRoundtrip:
    def test_tablegroup_preserved(self, plan):
        plan.tablegroups = [
            TableGroup(group_id=1, seats=[
                GroupSeat(x=1, y=0, shift_x=0.03, shift_y=-0.02, rotation=1.5),
                GroupSeat(x=2, y=0),
            ])
        ]
        restored = _roundtrip(plan)
        assert len(restored.tablegroups) == 1
        assert restored.tablegroups[0].group_id == 1
        gs = restored.tablegroups[0].seats[0]
        assert gs.shift_x == pytest.approx(0.03)
        assert gs.rotation == pytest.approx(1.5)


class TestColorPaletteRoundtrip:
    def test_palette_preserved(self, plan):
        plan.color_palette = {
            "gelb": PaletteEntry(meaning="Förderbedarf"),
        }
        restored = _roundtrip(plan)
        entry = restored.color_palette.get("gelb")
        assert entry is not None
        assert entry.meaning == "Förderbedarf"


class TestCustomSymbolsRoundtrip:
    def test_custom_symbol_preserved(self, plan):
        plan.custom_symbols = {
            "abc123": CustomSymbolDefinition(id="abc123", glyph="☕", meaning="Kaffee vergessen", shortcut="Ctrl+Shift+K"),
        }
        restored = _roundtrip(plan)
        entry = restored.custom_symbols.get("abc123")
        assert entry is not None
        assert entry.id == "abc123"
        assert entry.glyph == "☕"
        assert entry.meaning == "Kaffee vergessen"
        assert entry.shortcut == "Ctrl+Shift+K"

    def test_missing_field_defaults_to_empty(self, plan):
        """Altes Planformat ohne custom_symbols-Feld laedt weiterhin klaglos."""
        payload = serialize_plan(plan)
        del payload["custom_symbols"]
        restored = deserialize_plan(payload)
        assert restored.custom_symbols == {}

    def test_corrupted_shortcut_does_not_prevent_loading(self, plan):
        """Deserializer ist bewusst lenient: ein von Hand kaputt gemachter
        Shortcut-Wert fuehrt nicht zum Ladefehler des ganzen Plans."""
        payload = serialize_plan(plan)
        payload["custom_symbols"] = {
            "abc123": {"id": "abc123", "glyph": "☕", "meaning": "Kaffee vergessen", "shortcut": "not-a-valid-shortcut"},
        }
        restored = deserialize_plan(payload)
        entry = restored.custom_symbols.get("abc123")
        assert entry is not None
        assert entry.shortcut == "not-a-valid-shortcut"


class TestDocumentationRoundtrip:
    def test_grade_columns_preserved(self, plan):
        plan.documentation_of(UNASSIGNED_COURSE).grade_columns = [
            GradeColumn(column_id="abc12345", category="schriftlich", title="Mathe 1")
        ]
        restored = _roundtrip(plan)
        col = restored.documentation_of(UNASSIGNED_COURSE).column_by_id("abc12345")
        assert col is not None
        assert col.title == "Mathe 1"

    def test_grade_column_weight_preserved(self, plan):
        plan.documentation_of(UNASSIGNED_COURSE).grade_columns = [
            GradeColumn(column_id="abc12345", category="sonstig", title="Referat", weight=2.5)
        ]
        assert _roundtrip(plan).documentation_of(UNASSIGNED_COURSE).column_by_id("abc12345").weight == 2.5

    @pytest.mark.parametrize(("raw", "expected"), [(None, 1.0), ("quatsch", 1.0), (-2, 0.0)])
    def test_missing_or_invalid_column_weight_is_normalized(self, plan, raw, expected):
        plan.documentation_of(UNASSIGNED_COURSE).grade_columns = [GradeColumn(column_id="abc12345", category="sonstig", title="Heft")]
        payload = serialize_plan(plan)
        column = payload["documentation"]["grade_columns"][0]
        if raw is None:
            column.pop("weight")
        else:
            column["weight"] = raw
        assert deserialize_plan(payload).documentation_of(UNASSIGNED_COURSE).column_by_id("abc12345").weight == expected

    def test_negative_category_percent_in_file_is_clamped(self, plan):
        payload = serialize_plan(plan)
        payload["documentation"]["grade_weighting"] = {"written_percent": -10, "sonstige_percent": 50}
        weighting = deserialize_plan(payload).documentation_of(UNASSIGNED_COURSE).weighting
        assert (weighting.written_percent, weighting.sonstige_percent) == (0, 50)

    def test_grade_weighting_preserved(self, plan):
        plan.documentation_of(UNASSIGNED_COURSE).weighting = GradeWeighting(written_percent=60, sonstige_percent=40)
        restored = _roundtrip(plan)
        assert restored.documentation_of(UNASSIGNED_COURSE).weighting.written_percent == 60

    def test_grade_scale_preserved(self, plan):
        plan.documentation_of(UNASSIGNED_COURSE).grade_scale = SCALE_POINTS_0_15
        restored = _roundtrip(plan)
        assert restored.documentation_of(UNASSIGNED_COURSE).grade_scale == SCALE_POINTS_0_15

    def test_missing_or_unknown_grade_scale_defaults_to_school_grades(self, plan):
        payload = serialize_plan(plan)
        payload["documentation"].pop("grade_scale")
        assert deserialize_plan(payload).documentation_of(UNASSIGNED_COURSE).grade_scale == SCALE_SCHOOL_1_6
        payload["documentation"]["grade_scale"] = "quatsch"
        assert deserialize_plan(payload).documentation_of(UNASSIGNED_COURSE).grade_scale == SCALE_SCHOOL_1_6

    def test_session_with_entries_preserved(self):
        sid = StudentId.new()
        plan = make_old_plan(students=[make_student(student_id=sid)])
        session = Session(
            date="2025-09-01",
            entries={sid: SessionEntry(symbols={"Beteiligung": 2}, note="Gut")},
        )
        plan.documentation_of(UNASSIGNED_COURSE).sessions.append(session)
        plan.documentation_of(UNASSIGNED_COURSE).grade_columns = [
            GradeColumn(column_id="col00001", category="schriftlich", title="A")
        ]

        restored = _roundtrip(plan)
        rs = restored.documentation_of(UNASSIGNED_COURSE).session_for_date("2025-09-01")
        assert rs is not None
        entry = rs.entries.get(sid)
        assert entry is not None
        assert entry.symbols == {"Beteiligung": 2}
        assert entry.note == "Gut"

    def test_empty_session_not_serialized(self):
        plan = make_old_plan()
        plan.documentation_of(UNASSIGNED_COURSE).sessions = [Session(date="2025-09-01")]
        payload = serialize_plan(plan)
        assert payload["documentation"]["sessions"] == []

    def test_participation_rating_preserved(self):
        sid = StudentId.new()
        plan = make_old_plan(students=[make_student(student_id=sid)])
        session = Session(date="2025-09-01", entries={sid: SessionEntry(participation="+")})
        plan.documentation_of(UNASSIGNED_COURSE).sessions.append(session)

        restored = _roundtrip(plan)
        entry = restored.documentation_of(UNASSIGNED_COURSE).session_for_date("2025-09-01").entries.get(sid)
        assert entry is not None
        assert entry.participation == "+"

    def test_participation_rating_star_preserved(self):
        sid = StudentId.new()
        plan = make_old_plan(students=[make_student(student_id=sid)])
        session = Session(date="2025-09-01", entries={sid: SessionEntry(participation="☆")})
        plan.documentation_of(UNASSIGNED_COURSE).sessions.append(session)

        restored = _roundtrip(plan)
        entry = restored.documentation_of(UNASSIGNED_COURSE).session_for_date("2025-09-01").entries.get(sid)
        assert entry is not None
        assert entry.participation == "☆"

    def test_participation_defaults_to_none_when_missing_in_json(self):
        sid = StudentId.new()
        plan = make_old_plan(students=[make_student(student_id=sid)])
        session = Session(date="2025-09-01", entries={sid: SessionEntry(note="Gut")})
        plan.documentation_of(UNASSIGNED_COURSE).sessions.append(session)
        payload = serialize_plan(plan)

        # Simuliert eine alte Plandatei ohne das "participation"-Feld.
        del payload["documentation"]["sessions"][0]["entries"][str(sid)]["participation"]
        restored = deserialize_plan(payload)

        entry = restored.documentation_of(UNASSIGNED_COURSE).session_for_date("2025-09-01").entries.get(sid)
        assert entry is not None
        assert entry.participation is None
        assert entry.note == "Gut"


class TestSnapshotRoundtrip:
    def test_snapshot_fields_preserved(self, anna_id, plan_with_anna):
        from kartograph.core.domain.models_v4 import Seat, SeatingSnapshot

        plan_with_anna.snapshots = [
            SeatingSnapshot(
                snapshot_id="deadbeef" * 4,
                name="Montag",
                created_at="2026-01-01T09:00:00",
                last_used_at="2026-01-02T10:00:00",
                teacher_seat=Seat(x=0, y=-1),
                seats={anna_id: Seat(x=1, y=0)},
            )
        ]
        restored = _roundtrip(plan_with_anna)
        assert len(restored.snapshots) == 1
        snap = restored.snapshots[0]
        assert snap.snapshot_id == "deadbeef" * 4
        assert snap.name == "Montag"
        assert snap.created_at == "2026-01-01T09:00:00"
        assert snap.last_used_at == "2026-01-02T10:00:00"
        assert snap.teacher_seat.x == 0 and snap.teacher_seat.y == -1
        assert snap.seats[anna_id].x == 1 and snap.seats[anna_id].y == 0

    def test_old_plan_without_snapshots_field_loads_empty(self, plan_with_anna):
        payload = serialize_plan(plan_with_anna)
        del payload["snapshots"]
        restored = deserialize_plan(payload)
        assert restored.snapshots == []


class TestSymbolOverridesRoundtrip:
    def test_overrides_preserved(self, plan):
        from kartograph.core.domain.models_v4 import SymbolOverride

        plan.symbol_overrides = {
            "Konzentration": SymbolOverride(name="Fokus", competence_ids=("konzentration.arbeiten",)),
            "Beteiligung": SymbolOverride(name="Mitarbeit"),
        }
        restored = _roundtrip(plan)
        assert restored.symbol_overrides == plan.symbol_overrides

    def test_missing_or_broken_field_means_no_overrides(self, plan):
        payload = serialize_plan(plan)
        del payload["symbol_overrides"]
        assert deserialize_plan(payload).symbol_overrides == {}
        payload["symbol_overrides"] = {"Konzentration": "kaputt", "": {"name": "x"}, "Leer": {}}
        assert deserialize_plan(payload).symbol_overrides == {}

    def test_renamed_legacy_key_is_mapped(self, plan):
        payload = serialize_plan(plan)
        payload["symbol_overrides"] = {"Mathem. Fachkompetenz": {"name": "Mathe"}}
        assert set(deserialize_plan(payload).symbol_overrides) == {"Fachkompetenz"}
