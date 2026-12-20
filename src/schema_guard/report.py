"""Build the plain-English pull request report."""

from __future__ import annotations

from dataclasses import dataclass, field

from .compat import Change
from .impact import Impact

MARKER = "<!-- schema-change-guard -->"


@dataclass
class SchemaResult:
    path: str
    mode: str
    changes: list[Change]
    impacts: list[Impact] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    error: str | None = None
    renames: list[tuple[str, str]] = field(default_factory=list)
    fail_on_rename: bool = False
    allowed_renames: set[str] = field(default_factory=set)

    @property
    def breaking(self) -> list[Change]:
        return [c for c in self.changes if c.breaking(self.mode)]

    @property
    def blocked_renames(self) -> list[tuple[str, str]]:
        """Likely renames that fail the check: only when asked for, and not signed off in config."""
        if not self.fail_on_rename:
            return []
        return [(o, n) for o, n in self.renames if rename_key(o, n) not in self.allowed_renames]


def rename_key(old: str, new: str) -> str:
    return f"{old}->{new}"


def _verdict(results: list[SchemaResult]) -> str:
    if any(r.error for r in results):
        return "⚠️ Could not check every schema"
    if any(r.breaking for r in results):
        return "❌ Breaking schema change"
    if any(r.blocked_renames for r in results):
        return "❌ Likely rename needs sign-off"
    if any(r.changes for r in results):
        return "✅ Compatible schema change"
    return "✅ No schema changes"


def to_markdown(results: list[SchemaResult], summary: str | None = None) -> str:
    lines = [MARKER, f"## {_verdict(results)}", ""]
    if summary:
        lines += [summary.strip(), ""]
    for r in results:
        lines.append(f"### `{r.path}` (compatibility mode: {r.mode})")
        if r.error:
            lines += [f"Could not check: {r.error}", ""]
            continue
        if not r.changes:
            lines += ["No changes.", ""]
            continue
        lines += ["| Result | Change |", "|---|---|"]
        for c in r.changes:
            mark = "❌ breaking" if c.breaking(r.mode) else "✅ safe"
            lines.append(f"| {mark} | {c.detail} |")
        lines.append("")
        if r.hints:
            lines += [f"- 💡 {h}" for h in r.hints] + [""]
        if r.blocked_renames:
            pairs = ", ".join(f"`{rename_key(o, n)}`" for o, n in r.blocked_renames)
            lines += [
                f"**Likely rename: {pairs}.** The registry allows this, but readers of the old name get nulls "
                "with no error, and a table fed from the topic can keep loading while the old column fills with "
                "nulls. If the rename is intended, "
                "write both fields for a period and back-fill, then add the pair to `allowed_renames` for this "
                "schema in `.schema-guard.yml` to sign it off.",
                "",
            ]
        if r.impacts:
            lines += ["**dbt models affected**", "", "| Model | Why |", "|---|---|"]
            lines += [f"| `{i.model}`{'' if i.direct else ' (downstream)'} | {i.reason} |" for i in r.impacts]
            lines.append("")
        if r.breaking:
            lines += [
                "**What this means.** Consumers that have not upgraded will fail to read new events, or the new "
                "schema will fail on existing data. Where a stream lands in tables (for example Iceberg tables "
                "fed from Kafka), a breaking change can stop the table updating until it is repaired.",
                "",
                "**Safer route.** Add new fields as optional with a default, keep old fields until every consumer "
                "has moved, and remove them in a later release.",
                "",
            ]
    return "\n".join(lines).rstrip() + "\n"
