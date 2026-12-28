"""Usecases für Noten-Operationen (Spalten, Einzelnoten, Gewichtung, Anzeige).

Noten werden über ``column_id`` (Spalte) und ``StudentId`` (Schüler) adressiert;
je Person und Spalte gibt es genau eine Note (``DocumentationBlock.grades``).
Jede Spalte trägt einen Faktor (``GradeColumn.weight``); die Regeln dazu
(gewichteter Mittelwert, 50/50-Rückfall, Faktor-Bereinigung) stehen in
``kartograph/core/domain/grade_weighting.py``.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Iterable, Mapping

from kartograph.core.domain.grade_scale import scale_for
from kartograph.core.domain.grade_weighting import (
    category_percents,
    normalize_factor,
    normalized_category_percents,
    weighted_mean,
)
from kartograph.core.domain.models_v4 import (
    DEFAULT_COLUMN_WEIGHT,
    GRADE_CATEGORIES,
    GRADE_CATEGORY_LABELS,
    DocumentationBlock,
    GradeCategory,
    GradeColumn,
    GradeWeighting,
    SeatingPlan,
)
from kartograph.core.domain.permanent_absence import accepts_entries
from kartograph.core.domain.plan_course import PlanCourse
from kartograph.core.domain.short_id import new_short_id
from kartograph.core.domain.student_id import StudentId
from kartograph.core.usecases.v4._shared import (
    _round_half_up_to_int,
    _round_half_up_to_two_decimals,
)

# (Notenwert, Spaltenfaktor) -- Eingabe für ``weighted_mean``.
GradePairs = list[tuple[float, float]]


def add_grade_column(
    plan: SeatingPlan, course: PlanCourse, category: str, title: str, weight: float = DEFAULT_COLUMN_WEIGHT
) -> tuple[SeatingPlan, str]:
    """Legt eine neue Notenspalte an.

    Ungültige Kategorien werden still ignoriert; ``column_id`` ist dann leer.

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        category: Eine von ``GRADE_CATEGORIES`` (``"schriftlich"``/``"sonstig"``).
        title: Anzeigetitel; leer ergibt einen Standardtitel.
        weight: Faktor der Spalte innerhalb ihrer Kategorie (bereinigt über
            ``normalize_factor``).

    Returns:
        Tupel aus (neuer Plan, neuer column_id).
    """
    clean_cat = str(category or "").strip().lower()
    if clean_cat not in GRADE_CATEGORIES:
        return deepcopy(plan), ""

    clean_title = (
        str(title or "").strip()
        or f"{GRADE_CATEGORY_LABELS[clean_cat]} {len(plan.documentation_of(course).grade_columns) + 1}"  # type: ignore[index]
    )
    next_plan = deepcopy(plan)
    column_id = new_short_id(c.column_id for c in plan.documentation_of(course).grade_columns)
    next_plan.documentation_of(course).grade_columns.append(
        GradeColumn(
            column_id=column_id,
            category=clean_cat,  # type: ignore[arg-type]
            title=clean_title,
            weight=normalize_factor(weight),
        )
    )
    return next_plan, column_id


def rename_grade_column(plan: SeatingPlan, course: PlanCourse, column_id: str, title: str) -> SeatingPlan:
    """Gibt der Notenspalte *column_id* einen neuen Titel (Kategorie, Faktor und Noten bleiben).

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        column_id: ID der Spalte; unbekannt = Plan unverändert.
        title: Neuer Titel (außen getrimmt).

    Returns:
        Neuer Plan.

    Raises:
        ValueError: Leerer Titel.
    """
    clean_title = str(title or "").strip()
    if not clean_title:
        raise ValueError("Der Titel darf nicht leer sein")
    next_plan = deepcopy(plan)
    for column in next_plan.documentation_of(course).grade_columns:
        if column.column_id == column_id:
            column.title = clean_title
    return next_plan


def record_grade(
    plan: SeatingPlan,
    course: PlanCourse,
    student_id: StudentId,
    column_id: str,
    grade: float | None,
) -> SeatingPlan:
    """Setzt oder löscht die Note einer Person in einer Spalte (eine Note je Spalte).

    ``grade=None`` entfernt die Note (``0`` ist bei Punkten ein gültiger Wert).
    Werte werden auf den Bereich der planweiten Notenskala geclampt
    (``plan.documentation.grade_scale``) — als letzte Sicherung, die GUI
    lehnt ungültige Eingaben bereits vorher ab.

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        student_id: ID des betroffenen Schülers.
        column_id: ID der Notenspalte.
        grade: Neue Note oder None zum Löschen.

    Returns:
        Neuer Plan mit der aktualisierten Note.
    """
    next_plan = deepcopy(plan)
    doc = next_plan.documentation_of(course)
    clean_col = str(column_id or "").strip()
    student = next_plan.classroom.student_by_id(student_id)
    if doc.column_by_id(clean_col) is None or student is None or not accepts_entries(student):
        return next_plan
    doc.set_grade(student_id, clean_col, None if grade is None else scale_for(doc.grade_scale).clamp(grade))
    return next_plan


def resolve_grade_conflicts(
    plan: SeatingPlan, course: PlanCourse, choices: Iterable[tuple[StudentId, str, float]]
) -> SeatingPlan:
    """Übernimmt die gewählten Noten für alte Mehrfachnoten; die Konflikte sind damit erledigt.

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        choices: ``(Schüler, Spalte, gewählte Note)``.

    Returns:
        Neuer Plan.
    """
    next_plan = deepcopy(plan)
    for student_id, column_id, value in choices:
        next_plan.documentation_of(course).set_grade(student_id, column_id, value)
    return next_plan


def set_grade_weighting(
    plan: SeatingPlan,
    course: PlanCourse,
    written_percent: int,
    sonstige_percent: int,
    column_weights: Mapping[str, float] | None = None,
) -> SeatingPlan:
    """Legt Kategorie-Prozente und Spaltenfaktoren in einem Schritt fest (ein Undo-Schritt).

    Prozente werden über ``normalized_category_percents`` bereinigt (negativ → 0,
    beide 0 → 50/50), Faktoren über ``normalize_factor``. Unbekannte Spalten-IDs
    in *column_weights* werden ignoriert, nicht genannte Spalten behalten ihren Faktor.

    Args:
        plan: Ausgangsplan.
        course: Kurs, dessen Notenbuch geändert wird.
        written_percent: Anteil der schriftlichen Note.
        sonstige_percent: Anteil der sonstigen Note.
        column_weights: ``column_id → Faktor`` (optional).

    Returns:
        Neuer Plan mit der aktualisierten Gewichtung.
    """
    next_plan = deepcopy(plan)
    doc = next_plan.documentation_of(course)
    written, sonstige = normalized_category_percents(written_percent, sonstige_percent)
    doc.weighting = GradeWeighting(written_percent=written, sonstige_percent=sonstige)
    for column_id, weight in (column_weights or {}).items():
        column = doc.column_by_id(column_id)
        if column is not None:
            column.weight = normalize_factor(weight)
    return next_plan


def compute_grade_display(
    plan: SeatingPlan,
    course: PlanCourse | None,
    student_id: StudentId,
    allow_provisional: bool = True,
) -> str:
    """Berechnet die Gesamtnoten-Anzeige für einen Schüler.

    Liegen sowohl schriftliche als auch sonstige Noten vor, wird die gewichtete
    Gesamtnote als ``"3.67"`` formatiert. Bei nur einer Kategorie und
    *allow_provisional=True* erscheint ein Klammerausdruck wie ``"(3)"``.

    Args:
        plan: Plan, aus dem gelesen wird.
        course: Kurs, dessen Notenbuch gelesen wird; ``None`` (kein Kurs gewählt) heißt leer.
        student_id: ID des Schülers.
        allow_provisional: Vorläufige Noten in Klammern zurückgeben.

    Returns:
        Formatierter Notenstring oder ``""``.
    """
    student = plan.classroom.student_by_id(student_id)
    if student is None or not student.is_named():
        return ""
    lists = _value_lists_for_student(plan, course, student_id)
    return _overall_display(lists, plan.documentation_or_empty(course).weighting, allow_provisional)


def compute_grade_subtotal_display(
    plan: SeatingPlan, course: PlanCourse | None, student_id: StudentId, category: str
) -> str:
    """Berechnet den (gewichteten) Durchschnitt einer Notenkategorie für einen Schüler.

    Args:
        plan: Plan, aus dem gelesen wird.
        course: Kurs, dessen Notenbuch gelesen wird; ``None`` (kein Kurs gewählt) heißt leer.
        student_id: ID des Schülers.
        category: Eine von ``GRADE_CATEGORIES``.

    Returns:
        Gerundeter Durchschnitt als String (z.B. ``"3"``), oder ``""``.
    """
    student = plan.classroom.student_by_id(student_id)
    if student is None or not student.is_named():
        return ""

    clean_cat = str(category or "").strip().lower()
    if clean_cat not in GRADE_CATEGORIES:
        return ""

    return _subtotal_display(_value_lists_for_student(plan, course, student_id)[clean_cat])  # type: ignore[index]


def _column_info(doc: DocumentationBlock) -> dict[str, tuple[GradeCategory, float]]:
    """Spalte → (Kategorie, Faktor) für alle Notenspalten des Plans.

    Args:
        doc: Dokumentationsblock des Plans.
    """
    return {col.column_id: (col.category, col.weight) for col in doc.grade_columns}


def _lists_by_category(
    columns: dict[str, float], column_info: dict[str, tuple[GradeCategory, float]]
) -> dict[GradeCategory, GradePairs]:
    """Ordnet die Noten einer Person ihren Kategorien zu, je mit Spaltenfaktor.

    Spalten ohne Definition zählen nicht.

    Args:
        columns: Spalte → Note.
        column_info: Spalte → (Kategorie, Faktor), siehe :func:`_column_info`.

    Returns:
        Dict mit allen Kategorien als Schlüssel (ggf. leere Listen) und
        ``(Note, Faktor)``-Paaren als Werten.
    """
    lists: dict[GradeCategory, GradePairs] = {category: [] for category in GRADE_CATEGORIES}
    for column_id, value in columns.items():
        info = column_info.get(column_id)
        if info is not None:
            category, weight = info
            lists[category].append((float(value), weight))
    return lists


def _value_lists_for_student(
    plan: SeatingPlan, course: PlanCourse | None, student_id: StudentId
) -> dict[GradeCategory, GradePairs]:
    """Sammelt alle ``(Note, Faktor)``-Paare eines Schülers je Kategorie.

    Args:
        plan: Plan, aus dem gelesen wird.
        course: Kurs, dessen Notenbuch gelesen wird; ``None`` (kein Kurs gewählt) heißt leer.
        student_id: ID des Schülers.

    Returns:
        Dict mit allen Kategorien als Schlüssel (ggf. leere Listen).
    """
    doc = plan.documentation_or_empty(course)
    return _lists_by_category(doc.grades.get(student_id, {}), _column_info(doc))


def _category_mean(pairs: GradePairs) -> int | None:
    """Gewichteter, auf eine ganze Zahl gerundeter Kategorie-Schnitt (``None`` ohne zählende Note).

    Args:
        pairs: ``(Note, Faktor)`` einer Kategorie.
    """
    mean = weighted_mean(pairs)
    return None if mean is None else _round_half_up_to_int(mean)


def _overall_display(
    lists: dict[GradeCategory, GradePairs],
    weighting: GradeWeighting,
    allow_provisional: bool,
) -> str:
    """Formatiert die Gesamtnote aus den Paaren aller Kategorien (SSOT der Formel).

    Jeder Kategorie-Schnitt wird mit den Spaltenfaktoren gewichtet, auf eine
    ganze Zahl gerundet und dann mit den Kategorie-Prozenten gewichtet
    (``"3.67"``). Zählt nur eine Kategorie (Faktorsumme > 0), entsteht eine
    vorläufige Note in Klammern (``"(3)"``) bzw. ``""`` ohne *allow_provisional*.
    Die Formel ist skalenneutral und gilt für Schulnoten wie Punkte.

    Args:
        lists: Kategorie → ``(Note, Faktor)``-Paare.
        weighting: Kategorie-Prozente des Plans (bereinigt über ``category_percents``).
        allow_provisional: Vorläufige Noten in Klammern zurückgeben.
    """
    means = {category: _category_mean(lists.get(category, [])) for category in GRADE_CATEGORIES}
    present = {category: mean for category, mean in means.items() if mean is not None}
    if not present:
        return ""
    if len(present) == len(GRADE_CATEGORIES):
        percents = category_percents(weighting)
        overall = sum(present[c] * percents[c] for c in GRADE_CATEGORIES) / sum(percents.values())
        return f"{_round_half_up_to_two_decimals(overall):.2f}"
    if not allow_provisional:
        return ""
    return f"({next(iter(present.values()))})"


def _subtotal_display(pairs: GradePairs) -> str:
    """Formatiert den gewichteten, auf eine ganze Zahl gerundeten Kategorie-Schnitt (``""`` ohne zählende Note).

    Args:
        pairs: ``(Note, Faktor)`` einer Kategorie für einen Schüler.
    """
    mean = _category_mean(pairs)
    return "" if mean is None else str(mean)


def collect_grade_value_lists_by_student(
    plan: SeatingPlan, course: PlanCourse | None,
) -> dict[StudentId, dict[GradeCategory, GradePairs]]:
    """Sammelt für alle Schüler gleichzeitig alle ``(Note, Faktor)``-Paare je Kategorie (ein Durchlauf).

    Gemeinsame Grundlage für :func:`compute_grade_display_by_student` und
    :func:`compute_grade_subtotal_display_by_student`. Ruft ein Aufrufer (wie die
    Doku-Tabelle) mehrere dieser Funktionen für denselben Plan auf, berechnet er
    dieses Ergebnis einmal und reicht es per ``value_lists=`` an alle weiter.

    Args:
        plan: Plan, aus dem gelesen wird.
        course: Kurs, dessen Notenbuch gelesen wird; ``None`` (kein Kurs gewählt) heißt leer.

    Returns:
        Dict von StudentId → (Dict von Kategorie → ``(Note, Faktor)``-Paaren).
    """
    doc = plan.documentation_or_empty(course)
    column_info = _column_info(doc)
    return {sid: _lists_by_category(columns, column_info) for sid, columns in doc.grades.items()}


def compute_grade_display_by_student(
    plan: SeatingPlan,
    course: PlanCourse | None,
    allow_provisional: bool = True,
    *,
    value_lists: dict[StudentId, dict[GradeCategory, GradePairs]] | None = None,
) -> dict[StudentId, str]:
    """Wie :func:`compute_grade_display`, aber für alle benannten Schüler in einem Durchlauf.

    Args:
        plan: Plan, aus dem gelesen wird.
        course: Kurs, dessen Notenbuch gelesen wird; ``None`` (kein Kurs gewählt) heißt leer.
        allow_provisional: Vorläufige Noten in Klammern zurückgeben.
        value_lists: Optional vorberechnetes Ergebnis von
            :func:`collect_grade_value_lists_by_student`, um einen erneuten
            Durchlauf zu vermeiden, wenn der Aufrufer ohnehin auch
            :func:`compute_grade_subtotal_display_by_student` für denselben
            Plan aufruft (siehe dortige Docstring).

    Returns:
        Dict von StudentId → formatierter Notenstring (auch ``""`` als Wert
        für Schüler ohne Note, damit Aufrufer nicht zwischen "fehlt im Dict"
        und "keine Note" unterscheiden müssen).
    """
    value_lists = value_lists if value_lists is not None else collect_grade_value_lists_by_student(plan, course)
    weighting = plan.documentation_or_empty(course).weighting
    results: dict[StudentId, str] = {}
    for student in plan.classroom.students:
        if not student.is_named():
            continue
        results[student.student_id] = _overall_display(
            value_lists.get(student.student_id, {}), weighting, allow_provisional
        )
    return results


def compute_grade_subtotal_display_by_student(
    plan: SeatingPlan,
    course: PlanCourse | None,
    category: str,
    *,
    value_lists: dict[StudentId, dict[GradeCategory, GradePairs]] | None = None,
) -> dict[StudentId, str]:
    """Wie :func:`compute_grade_subtotal_display`, aber für alle benannten Schüler in einem Durchlauf.

    Args:
        plan: Plan, aus dem gelesen wird.
        course: Kurs, dessen Notenbuch gelesen wird; ``None`` (kein Kurs gewählt) heißt leer.
        category: Eine von ``GRADE_CATEGORIES``.
        value_lists: Optional vorberechnetes Ergebnis von
            :func:`collect_grade_value_lists_by_student` (siehe dortige
            Docstring) — vermeidet einen erneuten Durchlauf, wenn diese
            Funktion mehrfach (z. B. für beide Kategorien) oder zusammen mit
            :func:`compute_grade_display_by_student` für denselben Plan
            aufgerufen wird.

    Returns:
        Dict von StudentId → formatierter Durchschnitt (auch ``""`` als Wert
        für Schüler ohne passende Note).
    """
    clean_cat = str(category or "").strip().lower()
    results: dict[StudentId, str] = {}
    if clean_cat not in GRADE_CATEGORIES:
        for student in plan.classroom.students:
            if student.is_named():
                results[student.student_id] = ""
        return results

    if value_lists is not None:
        resolved_lists = value_lists
    else:
        has_columns = any(col.category == clean_cat for col in plan.documentation_or_empty(course).grade_columns)
        resolved_lists = collect_grade_value_lists_by_student(plan, course) if has_columns else {}
    for student in plan.classroom.students:
        if not student.is_named():
            continue
        lists = resolved_lists.get(student.student_id)
        results[student.student_id] = _subtotal_display(lists[clean_cat] if lists else [])  # type: ignore[index]
    return results
