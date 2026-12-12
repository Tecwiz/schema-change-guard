# 0002. Static dbt impact scan instead of running dbt

Status: accepted

## Context

The most accurate lineage comes from a compiled dbt manifest with column-level lineage, but that needs a
database connection and credentials inside the pull request check.

## Decision

Scan model files directly. Render the common Jinja calls, parse with sqlglot, and match changed fields to
column names and JSON paths. Follow `ref` to list downstream models.

## Consequences

- Runs anywhere in seconds with no credentials.
- Heuristic: unusual macros can hide a reference. The README says so, and the report lists exactly which
  models were found.
- A later version could read `target/manifest.json` when it is available.
