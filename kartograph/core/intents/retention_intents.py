"""Intents für Löschfristen und die daraus entstandenen Tischvorlagen."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from stammbuch.retention import Deferral, RetentionPolicy

from kartograph.core.domain.leftover_data import SeatingTemplate
from kartograph.core.intents.base import Intent


@dataclass(frozen=True)
class RunRetentionIntent(Intent):
    """Führt die im Dialog „Löschfristen“ bestätigten Entscheidungen aus.

    Attributes:
        policy: Fristen, die bei der Entscheidung galten.
        today: Tag der Entscheidung.
        delete: Schlüssel der endgültig zu löschenden Einträge.
        defer: Zurückstellung je Schlüssel.
    """

    policy: RetentionPolicy
    today: date
    delete: tuple[str, ...] = ()
    defer: Mapping[str, Deferral] = field(default_factory=dict)


@dataclass(frozen=True)
class ApplySeatingTemplateIntent(Intent):
    """Stellt die leeren Tische von *template* im offenen Sitzplan auf."""

    template: SeatingTemplate
