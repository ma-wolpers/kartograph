"""Spalten-CSV für den Korrektor: Namensregel, Personenauswahl, Dateiformat."""

from __future__ import annotations

import csv
import io

from kartograph.core.domain.column_csv_export import build_column_csv_rows
from kartograph.infrastructure.exporters.column_csv_exporter import column_csv_bytes, export_column_csv
from tests.conftest import make_student


def _values(mapping: dict[str, str]):
    """``value_of`` nach Nachname (Testdaten haben eindeutige Nachnamen)."""
    return lambda student: mapping.get(student.last_name, "")


def test_first_names_and_surname_letters_only_for_namesakes():
    students = [
        make_student(x=0, first_name="Anna", last_name="Müller"),
        make_student(x=1, first_name="Anna", last_name="Schmidt"),
        make_student(x=2, first_name="Ben", last_name="Meier"),
    ]
    rows = build_column_csv_rows(students, "Gesamtnote", _values({"Müller": "2", "Schmidt": "3-", "Meier": "1,7"}))
    assert rows == [["Name", "Gesamtnote"], ["Anna M", "2"], ["Anna S", "3-"], ["Ben", "1,7"]]


def test_surname_prefix_grows_until_names_differ():
    students = [make_student(x=0, first_name="Tom", last_name="Maier"), make_student(x=1, first_name="Tom", last_name="Mayer")]
    names = [row[0] for row in build_column_csv_rows(students, "Note", _values({}))[1:]]
    assert names == ["Tom Mai", "Tom May"]


def test_nickname_replaces_the_first_name():
    rows = build_column_csv_rows([make_student(first_name="Maximilian", nickname="Max", last_name="Kern")], "N", _values({}))
    assert rows[1] == ["Max", ""]


def test_absent_and_unnamed_people_are_left_out_but_empty_values_stay():
    absent = make_student(x=0, first_name="Cem", last_name="Aydin")
    absent.permanently_absent = True
    empty_desk = make_student(x=1, first_name="", last_name="")
    present = make_student(x=2, first_name="Dana", last_name="Berg")
    rows = build_column_csv_rows([absent, empty_desk, present], "Referat", _values({"Aydin": "1"}))
    assert rows == [["Name", "Referat"], ["Dana", ""]]


def test_absent_namesake_does_not_force_a_surname_letter():
    absent = make_student(x=0, first_name="Eva", last_name="Roth")
    absent.permanently_absent = True
    rows = build_column_csv_rows([absent, make_student(x=1, first_name="Eva", last_name="Lang")], "N", _values({}))
    assert rows[1] == ["Eva", ""]


def test_rows_are_sorted_alphabetically_ignoring_case():
    students = [make_student(x=0, first_name="zoe", last_name="A"), make_student(x=1, first_name="Adam", last_name="B")]
    assert [row[0] for row in build_column_csv_rows(students, "N", _values({}))[1:]] == ["Adam", "zoe"]


def test_file_is_semicolon_separated_utf8_with_bom_and_keeps_multiline_notes():
    data = column_csv_bytes([["Name", "Notiz"], ["Jürgen", "erste\nzweite"], ["Ida", "2,3"]])
    assert data.startswith("\ufeff".encode("utf-8"))
    text = data.decode("utf-8-sig")
    assert text.splitlines()[0] == "Name;Notiz"
    assert list(csv.reader(io.StringIO(text, newline=""), delimiter=";")) == [
        ["Name", "Notiz"], ["Jürgen", "erste\nzweite"], ["Ida", "2,3"],
    ]


def test_export_writes_the_file(tmp_path):
    target = tmp_path / "spalte.csv"
    result = export_column_csv([["Name", "Note"], ["Anna", "2"]], target)
    assert result.artifacts and target.read_bytes() == column_csv_bytes([["Name", "Note"], ["Anna", "2"]])
