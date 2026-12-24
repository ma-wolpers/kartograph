"""Trendnoten (``grade_trend``) und ihre Anwendung in der Spalten-CSV (``column_csv_value_of``)."""

from __future__ import annotations

import pytest

from kartograph.core.domain.column_csv_export import column_csv_value_of
from kartograph.core.domain.grade_scale import POINTS_TO_GRADE, SCALE_POINTS_0_15, SCALE_SCHOOL_1_6
from kartograph.core.domain.grade_trend import trend_label, trend_text


@pytest.mark.parametrize(
    ("grade", "label"),
    [
        (2.1, "2"), (2.3, "2-"), (2.5, "2-3"),  # die Beispiele der Nutzerin
        (2.15, "2(-)"), (1.85, "2(+)"),  # Grenzfälle mittig zwischen Stufen derselben Note
        (2.45, "2-3"), (2.55, "2-3"), (2.44, "2-"), (2.56, "3+"),
        (1.5, "1-2"), (5.65, "5-6"), (0.85, "1(+)"), (1.15, "1(-)"),
        (3.67, "4+"), (0.7, "1+"), (6.0, "6"),
    ],
)
def test_trend_label(grade, label):
    assert trend_label(grade) == label


def test_every_anchor_has_a_plain_step():
    labels = [trend_label(float(anchor)) for anchor in POINTS_TO_GRADE]
    assert labels == ["6", "5-", "5", "5+", "4-", "4", "4+", "3-", "3", "3+", "2-", "2", "2+", "1-", "1", "1+"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [("2.3", "2-"), ("2,5", "2-3"), ("3.67", "4+"), ("(3)", "(3)"), ("(2.3)", "(2-)"), ("", ""), ("fehlt", "fehlt")],
)
def test_trend_text_keeps_brackets_and_non_numbers(text, expected):
    assert trend_text(text) == expected


def test_csv_value_is_trend_only_for_grade_columns_of_school_plans():
    raw = lambda _student: "2.3"  # noqa: E731
    assert column_csv_value_of(raw, holds_grade=True, scale_id=SCALE_SCHOOL_1_6)(None) == "2-"
    assert column_csv_value_of(raw, holds_grade=False, scale_id=SCALE_SCHOOL_1_6) is raw  # Notiz "2.3" bleibt
    assert column_csv_value_of(raw, holds_grade=True, scale_id=SCALE_POINTS_0_15) is raw  # Punkte bleiben Zahlen
