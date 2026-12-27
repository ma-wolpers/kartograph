"""Register: Lerngruppen, Mitglieder, Übertragen eines geöffneten Plans (nur erfundene Namen)."""

from __future__ import annotations

import pytest

from kartograph.core.domain.register import GroupKind, PersonName, Register, RegisterError
from kartograph.core.domain.student_id import StudentId
from kartograph.core.usecases.register_usecases import (
    add_members,
    add_person,
    create_group,
    delete_group,
    merge_group_edit,
    remove_members,
    rename_group,
)

ANNA, BEN = PersonName("Anna", "Müller"), PersonName("Ben", "Probe", "Benni")


@pytest.fixture
def school():
    """Klasse gr6 mit Anna und Ben, Kursgruppe ma1 mit Anna."""
    register, gr6 = create_group(Register(), "gr6", GroupKind.CLASS)
    register, ma1 = create_group(register, "ma1", GroupKind.COURSE_GROUP)
    register, anna = add_person(register, gr6.group_id, ANNA)
    register, ben = add_person(register, gr6.group_id, BEN)
    return add_members(register, ma1.group_id, (anna,)), gr6.group_id, ma1.group_id, anna, ben


def test_home_class_is_derived_from_membership(school):
    """Die Stammklasse ist die Lerngruppe der Art Klasse, nicht die Kursgruppe."""
    register, _gr6, _ma1, anna, _ben = school
    assert [group.name for group in register.home_classes(anna)] == ["gr6"]
    assert [group.name for group in register.groups_of(anna)] == ["gr6", "ma1"]


def test_group_names_are_normalized_and_unique(school):
    """Leerzeichen werden Bindestriche; gleicher Name in anderer Schreibweise ist vergeben."""
    register, gr6, *_ = school
    register, lila = create_group(register, " lila 5 ", GroupKind.CLASS)
    assert lila.name == "lila-5"
    with pytest.raises(RegisterError, match="gibt es schon"):
        create_group(register, "GR6", GroupKind.CLASS)
    with pytest.raises(RegisterError, match="gibt es schon"):
        rename_group(register, gr6, "Lila-5")
    with pytest.raises(RegisterError, match="nicht leer"):
        rename_group(register, gr6, "  ")
    assert rename_group(register, gr6, "Gr6").group_by_id(gr6).name == "Gr6"


def test_persons_without_group_disappear(school):
    """Ben steht nur in gr6 und verschwindet mit ihr; Anna bleibt über ma1."""
    register, gr6, ma1, anna, ben = school
    assert set(delete_group(register, gr6).persons) == {anna}
    assert set(remove_members(register, gr6, (ben,)).persons) == {anna}
    assert delete_group(delete_group(register, gr6), ma1) == Register()


def test_same_name_stays_two_persons(school):
    """Namensvettern werden nie zusammengelegt."""
    register, gr6, _ma1, anna, _ben = school
    register, other = add_person(register, gr6, ANNA)
    assert other != anna and register.persons[other] == register.persons[anna]


def test_only_known_and_named_persons(school):
    """Leere Namen und unbekannte IDs werden abgelehnt."""
    register, gr6, *_ = school
    with pytest.raises(RegisterError, match="Namen"):
        add_person(register, gr6, PersonName())
    with pytest.raises(RegisterError, match="nicht im Register"):
        add_members(register, gr6, (StudentId.new(),))
    with pytest.raises(RegisterError, match="nicht .mehr."):
        remove_members(register, "weg", ())


def test_edit_in_one_group_renames_in_all(school):
    """Eine Umbenennung im Plan von ma1 gilt auch in gr6."""
    register, gr6, ma1, anna, ben = school
    merged, conflicts = merge_group_edit(register, ma1, {anna: ANNA}, {anna: PersonName("Anna", "Beispiel")})
    assert conflicts == ()
    assert merged.persons[anna].last_name == "Beispiel"
    assert merged.group_by_id(gr6).member_ids == (anna, ben)


def test_unchanged_plan_does_not_overwrite_newer_register(school):
    """Der Plan kennt den alten Namen, ändert aber nichts: Der neue Name im Register bleibt."""
    register, gr6, ma1, anna, ben = school
    newer, _ = merge_group_edit(register, ma1, {anna: ANNA}, {anna: PersonName("Anne", "Müller")})
    merged, conflicts = merge_group_edit(newer, gr6, {anna: ANNA, ben: BEN}, {anna: ANNA, ben: BEN})
    assert merged is newer and conflicts == ()


def test_two_different_renames_are_a_conflict(school):
    """Der Name im Register bleibt, der eigene wird gemeldet statt still verworfen."""
    register, gr6, ma1, anna, _ben = school
    newer, _ = merge_group_edit(register, ma1, {anna: ANNA}, {anna: PersonName("Anne", "Müller")})
    mine = PersonName("Anja", "Müller")
    merged, conflicts = merge_group_edit(newer, gr6, {anna: ANNA}, {anna: mine})
    assert merged.persons[anna] == PersonName("Anne", "Müller")
    assert [(c.person_id, c.kept, c.rejected) for c in conflicts] == [(anna, PersonName("Anne", "Müller"), mine)]


def test_same_rename_on_both_sides_is_no_conflict(school):
    """Zweimal dieselbe Änderung widerspricht sich nicht."""
    register, gr6, ma1, anna, _ben = school
    new = PersonName("Anne", "Müller")
    newer, _ = merge_group_edit(register, ma1, {anna: ANNA}, {anna: new})
    assert merge_group_edit(newer, gr6, {anna: ANNA}, {anna: new}) == (newer, ())


def test_new_and_removed_desks_change_membership(school):
    """Neue Personen kommen dazu, gelöschte gehen; Mitglieder ohne Platz bleiben."""
    register, gr6, _ma1, anna, ben = school
    cem = StudentId.new()
    merged, _ = merge_group_edit(register, gr6, {anna: ANNA}, {cem: PersonName("Cem", "Muster")})
    assert merged.group_by_id(gr6).member_ids == (ben, cem)
    assert set(merged.persons) == {anna, ben, cem}


def test_undo_of_a_removal_brings_the_person_back(school):
    """Nach dem Löschen kennt das Register Ben nicht mehr; Undo im Plan trägt ihn wieder ein."""
    register, gr6, _ma1, _anna, ben = school
    removed, _ = merge_group_edit(register, gr6, {ben: BEN}, {})
    assert ben not in removed.persons
    restored, _ = merge_group_edit(removed, gr6, {}, {ben: BEN})
    assert restored.persons[ben] == BEN and ben in restored.group_by_id(gr6).member_ids


def test_saving_an_open_plan_does_not_revive_removed_persons(school):
    """Wurde Ben anderswo entfernt (z. B. nach Ablauf der Löschfrist), bringt Speichern ihn nicht zurück."""
    register, gr6, _ma1, anna, ben = school
    removed = remove_members(register, gr6, (ben,))
    merged, conflicts = merge_group_edit(removed, gr6, {anna: ANNA, ben: BEN}, {anna: ANNA, ben: BEN})
    assert merged is removed and conflicts == ()
