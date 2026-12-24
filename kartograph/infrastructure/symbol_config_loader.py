"""Lädt den programmweiten Katalog — Symbole und Kompetenzen — aus den lokalen Arbeitskopien.

Einziger Einstieg: :func:`load_catalog`. Ablauf:

1. beide Arbeitskopien laden, reparieren und um neue Standardeinträge ergänzen
   (gemeinsame Regel in ``catalog_working_copy.py``);
2. geänderte Dateien schreiben — Kompetenzen zuerst, weil Symbole auf sie verweisen;
3. beide Listen über ``catalog_codec.py`` (einzige Stelle des JSON-Formats) parsen.

Arbeitskopien im Format vor 2026-11-18 (``meaning`` + eigene Legende je
Diagnosesymbol) werden nicht mehr umgestellt; ihre Einträge sind ungültig, und
die Datei fällt auf die Standards zurück (mit Hinweis).

Formulierungsregeln für Kompetenzen und die Checkliste für neue Symbole:
``docs/SYMBOLE.md``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from bw_gui.files import AssetRoot

from kartograph.core.domain.symbol_catalog import CatalogContents
from kartograph.infrastructure.catalog_codec import codepoint_key, competence_from_item, parse_shortcut, symbol_from_item
from kartograph.infrastructure.catalog_working_copy import (
    WorkingCopy,
    WorkingCopySpec,
    load_working_copy,
    reset_working_copy,
    write_working_copy,
)

_DEFAULTS = AssetRoot(__file__)
"""Ordner der versionierten Standarddateien (gebündelt, nur lesend)."""

DEFAULT_SYMBOLS_PATH = _DEFAULTS.root / "default_symbols.json"
"""Einzige Quelle der eingebauten Symbole (reine Datendatei, versioniert)."""

DEFAULT_COMPETENCES_PATH = _DEFAULTS.root / "default_competences.json"
"""Einzige Quelle der eingebauten Kompetenzen und ihrer Stufentexte (reine Datendatei, versioniert)."""

_T = TypeVar("_T")


def _admit_new_symbol(item: dict, items: list) -> str | None:
    """Lässt das Kürzel eines neuen Standardsymbols weg, wenn die Arbeitskopie es schon vergibt.

    Args:
        item: Neuer Standardeintrag (wird verändert).
        items: Vorhandene Einträge der Arbeitskopie.

    Returns:
        Hinweistext bei einem Konflikt, sonst ``None``.
    """
    shortcut = parse_shortcut(item.get("shortcut"))
    used = {parse_shortcut(other.get("shortcut")) for other in items if isinstance(other, dict)} - {None}
    if shortcut is None or shortcut not in used:
        return None
    item["shortcut"] = None
    return f"„{item.get('key')}“ ohne Kürzel ergänzt ({shortcut.upper()} ist schon vergeben)"


def _previous_codepoints(item: dict) -> tuple[str, ...]:
    """Frühere Codepoints eines Standardsymbols (``replaces_codepoints``, nach einem Glyphenwechsel).

    Args:
        item: Standardeintrag.
    """
    raw = item.get("replaces_codepoints")
    return tuple(key for value in raw if (key := codepoint_key(value))) if isinstance(raw, list) else ()


def _adopt_codepoint(own: dict, default_item: dict) -> None:
    """Übernimmt nur das neue Zeichen eines Standardsymbols in den vorhandenen Eintrag.

    Args:
        own: Eintrag der Arbeitskopie (behält Name, Kürzel, Kompetenzen).
        default_item: Standardeintrag mit dem neuen Codepoint.
    """
    own["codepoint"] = default_item["codepoint"]


SYMBOL_SPEC = WorkingCopySpec(
    label="Symbol-Konfiguration",
    list_key="symbols",
    known_key="known_builtin_codepoints",
    defaults=_DEFAULTS,
    default_name=DEFAULT_SYMBOLS_PATH.name,
    identity=lambda item: codepoint_key(item.get("codepoint")),
    admit_new=_admit_new_symbol,
    previous_identities=_previous_codepoints,
    adopt_identity=_adopt_codepoint,
)

COMPETENCE_SPEC = WorkingCopySpec(
    label="Kompetenz-Konfiguration",
    list_key="competences",
    known_key="known_builtin_competence_ids",
    defaults=_DEFAULTS,
    default_name=DEFAULT_COMPETENCES_PATH.name,
    identity=lambda item: str(item.get("id") or "").strip() or None,
)


def load_catalog(symbols_path: Path, competences_path: Path) -> CatalogContents:
    """Lädt, repariert und ergänzt beide Arbeitskopien und parst sie.

    Enthält eine Datei nach dem Parsen keinen einzigen gültigen Eintrag, wird sie
    aus der Standarddatei neu geschrieben — die Anwendung startet nie ganz ohne
    Symbole oder Kompetenzen.

    Args:
        symbols_path: Arbeitskopie ``config/symbols.json``.
        competences_path: Arbeitskopie ``config/competences.json``.

    Raises:
        ValueError: Ein Pfad ist die versionierte Standarddatei.
    """
    competence_copy = load_working_copy(competences_path, COMPETENCE_SPEC)
    symbol_copy = load_working_copy(symbols_path, SYMBOL_SPEC)
    warnings = competence_copy.warnings + symbol_copy.warnings
    if competence_copy.dirty:
        write_working_copy(competences_path, competence_copy.payload, COMPETENCE_SPEC)
    if symbol_copy.dirty:
        write_working_copy(symbols_path, symbol_copy.payload, SYMBOL_SPEC)
    competences = _parse_or_reset(competences_path, competence_copy, COMPETENCE_SPEC, competence_from_item, warnings)
    symbols = _parse_or_reset(symbols_path, symbol_copy, SYMBOL_SPEC, symbol_from_item, warnings)
    return CatalogContents(symbols, competences, "\n".join(warnings) or None)


def _parse_or_reset(
    path: Path,
    copy: WorkingCopy,
    spec: WorkingCopySpec,
    parse: Callable[[object], _T | None],
    warnings: list[str],
) -> tuple[_T, ...]:
    """Parst die Einträge von *copy*; ohne gültigen Eintrag Rückfall auf die Standards.

    Args:
        path: Arbeitskopie (wird beim Rückfall neu geschrieben).
        copy: Geladene Arbeitskopie.
        spec: Katalogbeschreibung.
        parse: Codec-Funktion für einen Eintrag.
        warnings: Hinweisliste (wird beim Rückfall ergänzt).
    """
    parsed = tuple(entry for item in copy.items(spec) if (entry := parse(item)) is not None)
    if parsed:
        return parsed
    payload = reset_working_copy(path, spec)
    warnings.append(f"{spec.label} ohne gültige Einträge; Standardwerte wurden nach {path} geschrieben.")
    return tuple(entry for item in payload[spec.list_key] if (entry := parse(item)) is not None)
