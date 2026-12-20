# 0003. Optional check that fails on a likely rename

Status: accepted

## Context

A rename of an optional field is a remove plus an add. Every compatibility mode allows that, so the
schema registry accepts it. Real Avro reads show the data loss is silent in both directions: a reader on the
old schema gets null for the old name, and a reader on the new schema gets null for the new name when it reads
old events. An Avro alias on the new field only fixes the second case. A table fed from the topic can keep
loading while the old column fills with nulls, so load and freshness checks stay green.

Version 0.1.0 spotted likely renames but only as a hint. The check still passed.

## Decision

Add an opt-in rule. With `--fail-on-rename` (or `fail_on_rename: true` in `.schema-guard.yml`, or
`fail-on-rename: "true"` in the Action), a likely rename fails the check. A person signs off an intended
rename by adding it to `allowed_renames` for that schema, so the sign-off is reviewed in the same pull request.

A likely rename is a removed field and an added field with the same type under the same parent.

## Consequences

- Off by default, so existing users see no change in pass or fail.
- Heuristic: two unrelated changes of the same type can be flagged. The sign-off list handles that.
- A rename that also changes the type is not flagged as a rename. If the removed field was required, FORWARD
  and FULL modes still catch it as a breaking change.
- Rules decide pass or fail; the optional summary does not (ADR 0001).
