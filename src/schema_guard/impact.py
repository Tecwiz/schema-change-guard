"""Find dbt models affected by a schema change.

The scan is static. It renders the common dbt Jinja calls (ref, source, var,
config) into plain SQL, parses each model, and records which sources, models
and column names it reads. A changed field `customer.id` matches a column
`id`, a column `customer_id`, or a JSON path in a string literal such as
'$.customer.id'. Models downstream of an affected model are listed too.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import sqlglot
from sqlglot import exp

_REF = re.compile(r"\{\{\s*ref\(\s*['\"]([\w.]+)['\"]\s*\)\s*\}\}")
_SOURCE = re.compile(r"\{\{\s*source\(\s*['\"](\w+)['\"]\s*,\s*['\"](\w+)['\"]\s*\)\s*\}\}")
_VAR = re.compile(r"\{\{\s*var\(\s*['\"](\w+)['\"](?:\s*,\s*['\"]?([^'\")]*)['\"]?)?\s*\)\s*\}\}")
_ANY_EXPR = re.compile(r"\{\{.*?\}\}", re.S)
_ANY_TAG = re.compile(r"\{%.*?%\}", re.S)
_COMMENT = re.compile(r"\{#.*?#\}", re.S)


@dataclass
class Model:
    name: str
    path: Path
    refs: set[str] = field(default_factory=set)
    sources: set[str] = field(default_factory=set)
    columns: set[str] = field(default_factory=set)
    literals: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class Impact:
    model: str
    path: str
    reason: str
    direct: bool


def render(sql: str) -> tuple[str, set[str], set[str]]:
    refs = set(_REF.findall(sql))
    sources = {f"{s}.{t}" for s, t in _SOURCE.findall(sql)}
    out = _COMMENT.sub("", sql)
    out = _REF.sub(lambda m: m.group(1).replace(".", "__"), out)
    out = _SOURCE.sub(lambda m: f"{m.group(1)}__{m.group(2)}", out)
    out = _VAR.sub(lambda m: f"'{m.group(2)}'" if m.group(2) else "NULL", out)
    out = _ANY_EXPR.sub("NULL", out)
    out = _ANY_TAG.sub("", out)
    return out, refs, sources


def scan_dbt_project(root: str | Path) -> dict[str, Model]:
    root = Path(root)
    models = {}
    for path in sorted((root / "models").rglob("*.sql")):
        rendered, refs, sources = render(path.read_text())
        model = Model(path.stem, path, refs, sources)
        try:
            for tree in sqlglot.parse(rendered, read="snowflake"):
                if tree is None:
                    continue
                model.columns |= {c.name.lower() for c in tree.find_all(exp.Column)}
                model.literals |= {lit.this.lower() for lit in tree.find_all(exp.Literal) if lit.is_string}
        except sqlglot.errors.ParseError:
            words = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", rendered)
            model.columns |= {w.lower() for w in words}
            model.literals |= {s.lower() for s in re.findall(r"'([^']*)'", rendered)}
        models[model.name] = model
    return models


def _candidates(path: str) -> set[str]:
    parts = path.lower().split(".")
    return {parts[-1], "_".join(parts)}


def _mentions(model: Model, path: str) -> bool:
    if model.columns & _candidates(path):
        return True
    dotted = path.lower()
    return any(dotted in lit or dotted.replace(".", ":") in lit for lit in model.literals)


def find_impacts(models: dict[str, Model], dbt_source: str, changed_paths: list[str]) -> list[Impact]:
    impacts: dict[str, Impact] = {}
    direct = [m for m in models.values() if dbt_source in m.sources]
    for m in direct:
        hits = [p for p in changed_paths if _mentions(m, p)]
        if hits:
            impacts[m.name] = Impact(m.name, str(m.path), f"reads {dbt_source} and uses {', '.join(hits)}", True)

    frontier = list(impacts)
    while frontier:
        parent = frontier.pop()
        for m in models.values():
            if parent in m.refs and m.name not in impacts:
                hits = [p for p in changed_paths if _mentions(m, p)]
                reason = f"builds on {parent}" + (f" and uses {', '.join(hits)}" if hits else "")
                impacts[m.name] = Impact(m.name, str(m.path), reason, False)
                frontier.append(m.name)
    return sorted(impacts.values(), key=lambda i: (not i.direct, i.model))
