"""Optional plain-English summary written by Claude.

The rule-based report is the source of truth. The summary only restates it for
people who do not read schemas, and it is skipped when no API key is set.
Not run in CI.
"""

from __future__ import annotations

import os

from .report import SchemaResult, to_markdown

PROMPT = """You are reviewing a pull request that changes event schemas.
Below is an automated compatibility report. Write three to five plain-English sentences
for a product owner: what changed, whether anything breaks and for whom, and the safest next step.
Do not add facts that are not in the report. Do not use headings or bullet points.

{report}"""


def llm_summary(results: list[SchemaResult]) -> str | None:  # pragma: no cover - needs an API key
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        import anthropic
    except ImportError:
        return None
    client = anthropic.Anthropic()
    reply = client.messages.create(
        model=os.environ.get("SCHEMA_GUARD_MODEL", "claude-sonnet-5-5"),
        max_tokens=400,
        messages=[{"role": "user", "content": PROMPT.format(report=to_markdown(results))}],
    )
    text = "".join(block.text for block in reply.content if block.type == "text").strip()
    return f"**Summary (AI-written from the report below):** {text}" if text else None
