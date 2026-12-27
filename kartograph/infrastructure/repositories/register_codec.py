"""Register ↔ JSON-Dict (Format 1).

Anders als bei Plandateien wird hier nichts repariert oder ersetzt: Das Register
ist die einzige Quelle der Namen. Würde eine beschädigte Datei als leer oder
halb gefüllt gelten, löschte das nächste Speichern den Rest.
"""

from __future__ import annotations

from types import MappingProxyType

from stammbuch.learning_group import group_name_key

from kartograph.core.domain.register import GroupKind, LearningGroup, PersonName, Register
from kartograph.core.domain.student_id import StudentId

REGISTER_FORMAT = 1


class RegisterFormatError(ValueError):
    """Der Inhalt der Registerdatei ist kein gültiges Register dieser Version."""


def serialize_register(register: Register) -> dict:
    """Wandelt *register* in ein JSON-kompatibles Dict um.

    Args:
        register: Zu speichernder Stand.
    """
    return {
        "format_version": REGISTER_FORMAT,
        "persons": {
            str(person_id): {"first_name": n.first_name, "last_name": n.last_name, "nickname": n.nickname}
            for person_id, n in register.persons.items()
        },
        "groups": [
            {
                "group_id": group.group_id,
                "name": group.name,
                "kind": group.kind.value,
                "member_ids": [str(person_id) for person_id in group.member_ids],
            }
            for group in register.groups
        ],
    }


def deserialize_register(payload: object) -> Register:
    """Liest ein Register aus *payload* und prüft seine Invarianten.

    Args:
        payload: Geparster Inhalt der Registerdatei.

    Raises:
        RegisterFormatError: Anderes Format, fehlende Felder, doppelte Gruppen,
            unbekannte Mitglieder.
    """
    if not isinstance(payload, dict) or payload.get("format_version") != REGISTER_FORMAT:
        raise RegisterFormatError("unbekanntes Format; möglicherweise von einer neueren Kartograph-Version")
    try:
        persons = {
            StudentId.of(raw_id): PersonName(str(n["first_name"]), str(n["last_name"]), str(n["nickname"]))
            for raw_id, n in payload["persons"].items()
        }
        groups = tuple(
            LearningGroup(
                group_id=str(raw["group_id"]),
                name=str(raw["name"]),
                kind=GroupKind(raw["kind"]),
                member_ids=tuple(StudentId.of(raw_id) for raw_id in raw["member_ids"]),
            )
            for raw in payload["groups"]
        )
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise RegisterFormatError(f"unvollständig oder beschädigt ({type(error).__name__})") from error
    if len({group.group_id for group in groups}) != len(groups):
        raise RegisterFormatError("eine Lerngruppe steht doppelt darin")
    if len({group_name_key(group.name) for group in groups}) != len(groups):
        raise RegisterFormatError("ein Lerngruppen-Name steht doppelt darin")
    if any(person_id not in persons for group in groups for person_id in group.member_ids):
        raise RegisterFormatError("einem Mitglied fehlt der Name")
    return Register(MappingProxyType(persons), groups)
