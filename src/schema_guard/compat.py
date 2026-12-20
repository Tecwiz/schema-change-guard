"""Compatibility rules, following schema registry modes.

BACKWARD: consumers using the new schema can read data written with the old one.
FORWARD:  consumers still on the old schema can read data written with the new one.
FULL:     both. This is the safe default for streams that land in tables, where a
          breaking change can stop the table from updating.
"""

from __future__ import annotations

from dataclasses import dataclass

from .schema_model import FieldSpec, Schema

MODES = {"BACKWARD", "FORWARD", "FULL", "NONE"}

# Type changes a reader can absorb (old type -> new type), as in Avro schema resolution.
_WIDENINGS = {
    ("int", "long"),
    ("int", "float"),
    ("int", "double"),
    ("long", "float"),
    ("long", "double"),
    ("float", "double"),
    ("string", "bytes"),
    ("bytes", "string"),
}


@dataclass(frozen=True)
class Change:
    kind: str  # field_added, field_removed, type_changed, became_required, became_optional, enum_*
    path: str
    detail: str
    breaks_backward: bool
    breaks_forward: bool

    def breaking(self, mode: str) -> bool:
        if mode == "NONE":
            return False
        if mode == "BACKWARD":
            return self.breaks_backward
        if mode == "FORWARD":
            return self.breaks_forward
        return self.breaks_backward or self.breaks_forward


def _readable_without(f: FieldSpec) -> bool:
    """Can a reader that expects this field cope when it is missing?"""
    return f.optional or f.has_default


def compare(old: Schema, new: Schema) -> list[Change]:
    changes: list[Change] = []
    old_f, new_f = old.fields, new.fields

    for path in sorted(new_f.keys() - old_f.keys()):
        f = new_f[path]
        changes.append(
            Change(
                "field_added",
                path,
                f"New field '{path}' ({f.type}, {'optional' if f.optional else 'required'}"
                f"{', has default' if f.has_default else ''}).",
                breaks_backward=not _readable_without(f),
                breaks_forward=False,
            )
        )

    for path in sorted(old_f.keys() - new_f.keys()):
        f = old_f[path]
        changes.append(
            Change(
                "field_removed",
                path,
                f"Field '{path}' ({f.type}) was removed.",
                breaks_backward=False,
                breaks_forward=not _readable_without(f),
            )
        )

    for path in sorted(old_f.keys() & new_f.keys()):
        a, b = old_f[path], new_f[path]
        if a.type != b.type:
            widening = (a.type, b.type) in _WIDENINGS
            changes.append(
                Change(
                    "type_changed",
                    path,
                    f"Type of '{path}' changed from {a.type} to {b.type}"
                    f"{' (a widening: new readers cope, old readers do not)' if widening else ''}.",
                    breaks_backward=not widening,
                    breaks_forward=True,
                )
            )
        if a.optional and not b.optional:
            changes.append(
                Change(
                    "became_required",
                    path,
                    f"Field '{path}' is now required.",
                    breaks_backward=not b.has_default,
                    breaks_forward=False,
                )
            )
        if not a.optional and b.optional:
            changes.append(
                Change(
                    "became_optional",
                    path,
                    f"Field '{path}' is now optional or nullable.",
                    breaks_backward=False,
                    breaks_forward=not a.has_default,
                )
            )
        if a.enum is not None and b.enum is not None:
            removed = sorted(set(a.enum) - set(b.enum))
            added = sorted(set(b.enum) - set(a.enum))
            if removed:
                changes.append(
                    Change(
                        "enum_values_removed",
                        path,
                        f"Allowed values removed from '{path}': {', '.join(removed)}.",
                        breaks_backward=True,
                        breaks_forward=False,
                    )
                )
            if added:
                changes.append(
                    Change(
                        "enum_values_added",
                        path,
                        f"Allowed values added to '{path}': {', '.join(added)}.",
                        breaks_backward=False,
                        breaks_forward=True,
                    )
                )
    return changes


def likely_renames(changes: list[Change], old: Schema, new: Schema) -> list[tuple[str, str]]:
    """Pairs (old, new) where a removed and an added field share a type and a parent.

    Under every compatibility mode an optional field can be removed and another added, so a rename
    passes the registry and the old column fills with nulls. This is a heuristic: it can flag two
    unrelated changes that happen to look like a rename.
    """
    removed = [c.path for c in changes if c.kind == "field_removed"]
    added = [c.path for c in changes if c.kind == "field_added"]
    pairs = []
    for r in removed:
        for a in added:
            same_parent = r.rpartition(".")[0] == a.rpartition(".")[0]
            if same_parent and old.fields[r].type == new.fields[a].type:
                pairs.append((r, a))
    return pairs


def rename_hints(changes: list[Change], old: Schema, new: Schema) -> list[str]:
    """Plain-English hints for likely renames."""
    return [
        f"'{r}' -> '{a}' looks like a rename. Renames are a remove plus an add, "
        "so consumers reading the old name lose the data. Prefer adding the new field, "
        "back-filling it, and removing the old one later."
        for r, a in likely_renames(changes, old, new)
    ]
