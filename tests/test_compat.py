from pathlib import Path

import pytest

from schema_guard.compat import compare, rename_hints
from schema_guard.schema_model import load_schema_file

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "example" / "schemas"
FX = ROOT / "tests" / "fixtures"


def kinds(changes, mode="FULL"):
    return {(c.kind, c.path, c.breaking(mode)) for c in changes}


def test_json_breaking_changes_are_found():
    old, new = (
        load_schema_file(EX / "order_event.schema.json"),
        load_schema_file(FX / "order_event_breaking.schema.json"),
    )
    found = kinds(compare(old, new))
    assert ("field_added", "channel", True) in found
    assert ("field_removed", "customer.id", True) in found
    assert ("type_changed", "amount", True) in found
    assert ("enum_values_added", "event_type", True) in found


def test_optional_field_with_default_is_safe_under_full():
    old, new = load_schema_file(EX / "order_event.schema.json"), load_schema_file(FX / "order_event_safe.schema.json")
    changes = compare(old, new)
    assert [c.kind for c in changes] == ["field_added"]
    assert not changes[0].breaking("FULL")


def test_rename_is_spotted():
    old, new = (
        load_schema_file(EX / "order_event.schema.json"),
        load_schema_file(FX / "order_event_breaking.schema.json"),
    )
    hints = rename_hints(compare(old, new), old, new)
    assert any("customer.id" in h and "customer.customer_id" in h for h in hints)


@pytest.mark.parametrize(
    ("mode", "breaking_kinds"),
    [
        ("BACKWARD", {"field_added", "enum_values_removed"}),
        ("FORWARD", {"type_changed"}),
        ("FULL", {"field_added", "enum_values_removed", "type_changed"}),
        ("NONE", set()),
    ],
)
def test_avro_rules_depend_on_mode(mode, breaking_kinds):
    old, new = load_schema_file(EX / "customer.avsc"), load_schema_file(FX / "customer_v2.avsc")
    changes = compare(old, new)
    assert {c.kind for c in changes if c.breaking(mode)} == breaking_kinds


def test_widening_is_safe_for_new_readers_only():
    old, new = load_schema_file(EX / "customer.avsc"), load_schema_file(FX / "customer_v2.avsc")
    change = next(c for c in compare(old, new) if c.kind == "type_changed")
    assert change.breaks_backward is False
    assert change.breaks_forward is True


def test_nested_paths_and_nullability_are_read():
    s = load_schema_file(EX / "order_event.schema.json")
    assert s.fields["customer.id"].optional is False
    assert s.fields["customer.segment"].optional is True
    assert s.fields["currency"].has_default is True
