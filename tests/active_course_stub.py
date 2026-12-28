"""Baustein für Fenster-Testdoubles ohne ``StateApplyMixin``: Ein Kurs ist gewählt."""

from __future__ import annotations

from kartograph.adapters.gui._mixin_state_apply import StateApplyMixin
from tests.conftest import COURSE


class ActiveCourseStub:
    """Liefert den Testkurs und dazu denselben Lesezugriff wie das echte Hauptfenster."""

    active_course = COURSE
    active_documentation = StateApplyMixin.active_documentation
