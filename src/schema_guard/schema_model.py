"""Load JSON Schema and Avro schemas into one flat, comparable model.

Nested objects and records are flattened to dotted paths, for example
`customer.address.postcode`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class FieldSpec:
    path: str
    type: str  # normalised primitive type, e.g. string, int, long, double, boolean, object, array
    optional: bool  # may be absent or null
    has_default: bool = False
    enum: tuple[str, ...] | None = None


@dataclass
class Schema:
    name: str
    fields: dict[str, FieldSpec] = field(default_factory=dict)


# ---------- JSON Schema ----------

_JSON_TYPES = {
    "integer": "long",
    "number": "double",
    "string": "string",
    "boolean": "boolean",
    "object": "object",
    "array": "array",
}


def _json_type(node: dict) -> tuple[str, bool]:
    t = node.get("type")
    nullable = False
    if isinstance(t, list):
        nullable = "null" in t
        t = next((x for x in t if x != "null"), "null")
    if t is None and "enum" in node:
        t = "string"
    if t is None and "properties" in node:
        t = "object"
    return _JSON_TYPES.get(t, str(t)), nullable


def _walk_json(node: dict, prefix: str, parent_required: bool, out: dict) -> None:
    required = set(node.get("required", []))
    for name, child in (node.get("properties") or {}).items():
        path = f"{prefix}{name}"
        ftype, nullable = _json_type(child)
        optional = (name not in required) or nullable or not parent_required
        enum = tuple(str(v) for v in child["enum"]) if "enum" in child else None
        out[path] = FieldSpec(path, ftype, optional, "default" in child, enum)
        if ftype == "object":
            _walk_json(child, f"{path}.", parent_required and not optional, out)


def load_json_schema(doc: dict, name: str = "schema") -> Schema:
    schema = Schema(doc.get("title", name))
    _walk_json(doc, "", True, schema.fields)
    return schema


# ---------- Avro ----------

_AVRO_PRIMITIVES = {"null", "boolean", "int", "long", "float", "double", "bytes", "string"}


def _avro_type(t) -> tuple[str, bool, dict | None]:
    """Return (type name, nullable, nested record or enum definition)."""
    if isinstance(t, list):
        non_null = [x for x in t if x != "null"]
        nullable = len(non_null) < len(t)
        inner = non_null[0] if len(non_null) == 1 else "union"
        name, _, nested = _avro_type(inner) if inner != "union" else ("union", False, None)
        return name, nullable, nested
    if isinstance(t, dict):
        kind = t.get("type")
        if kind == "record":
            return "object", False, t
        if kind == "enum":
            return "enum", False, t
        if kind == "array":
            return "array", False, None
        if kind == "map":
            return "map", False, None
        logical = t.get("logicalType")
        base, nullable, _ = _avro_type(kind)
        return (f"{base}:{logical}" if logical else base), nullable, None
    return str(t), False, None


def _walk_avro(record: dict, prefix: str, out: dict) -> None:
    for f in record.get("fields", []):
        path = f"{prefix}{f['name']}"
        ftype, nullable, nested = _avro_type(f["type"])
        enum = tuple(nested["symbols"]) if nested and nested.get("type") == "enum" else None
        if enum is not None:
            ftype = "string"
        out[path] = FieldSpec(path, ftype, nullable, "default" in f, enum)
        if nested and nested.get("type") == "record":
            _walk_avro(nested, f"{path}.", out)


def load_avro_schema(doc: dict) -> Schema:
    schema = Schema(doc.get("name", "record"))
    _walk_avro(doc, "", schema.fields)
    return schema


def load_schema_text(text: str, fmt: str, name: str = "schema") -> Schema:
    doc = json.loads(text)
    if fmt == "avro":
        return load_avro_schema(doc)
    if fmt == "json":
        return load_json_schema(doc, name)
    raise ValueError(f"Unknown schema format: {fmt}. Use json or avro.")


def load_schema_file(path: str | Path, fmt: str | None = None) -> Schema:
    path = Path(path)
    fmt = fmt or ("avro" if path.suffix in {".avsc", ".avro"} else "json")
    return load_schema_text(path.read_text(), fmt, path.stem)
