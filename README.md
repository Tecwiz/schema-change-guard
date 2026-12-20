# Schema Change Guard

A GitHub Action that catches breaking event schema changes in a pull request, before they reach production,
and tells you which dbt models they affect.

Changing an event schema looks harmless in review: rename a field, tighten a type, add a required field.
Downstream it can stop consumers reading events, fail dbt models, or stop a stream-fed table updating. This
Action compares every configured schema with its version on the base branch, applies schema registry
compatibility rules, scans your dbt project for models that use the changed fields, and posts a plain-English
report on the pull request.

```
❌ Breaking schema change

| Result      | Change                                              |
|-------------|-----------------------------------------------------|
| ❌ breaking | Field 'customer.id' (string) was removed.           |
| ❌ breaking | Type of 'amount' changed from double to string.     |
| ✅ safe     | New field 'channel' (string, optional, has default). |

💡 'customer.id' -> 'customer.customer_id' looks like a rename. ...

dbt models affected
| stg_order_events            | reads kafka.order_events and uses customer.id |
| fct_orders (downstream)     | builds on stg_order_events and uses customer.id |
```

## What it checks

- **Formats:** JSON Schema and Avro, including nested objects and records, nullable unions, defaults and enums.
- **Modes:** `BACKWARD`, `FORWARD`, `FULL` (default) and `NONE`, with the same meaning as a schema registry.
- **Rules:** added and removed fields, type changes (Avro widenings such as int to long are handled), fields
  becoming required or optional, enum values added or removed, and likely renames.
- **Likely renames (optional rule):** a rename of an optional field passes every compatibility mode, and
  readers get nulls with no error. Turn on `fail_on_rename` to fail the check until someone signs the rename
  off in `allowed_renames` ([ADR 0003](docs/adr/0003-fail-on-likely-rename.md)).
- **dbt impact:** renders `ref`, `source`, `var` and `config` calls, parses each model, and matches changed
  fields to columns (`customer.id` matches `id`, `customer_id` or a JSON path such as `payload:customer.id`).
  Downstream models are followed through `ref`.
- **Summary (optional):** a short plain-English summary written by Claude from the rule-based report, for
  people who do not read schemas. The rules decide the verdict; the summary only restates it.

## Use it

1. Add `.schema-guard.yml` to your repository:

```yaml
mode: FULL
fail_on_rename: true                    # optional: fail on a likely rename (default false)
dbt_project: path/to/dbt
schemas:
  - path: schemas/order_event.schema.json
    format: json
    dbt_source: kafka.order_events      # source_name.table_name in your dbt sources
  - path: schemas/customer.avsc
    format: avro
    dbt_source: kafka.customers
    allowed_renames: ["email_opt_in -> marketing_opt_in"]   # signed-off renames
```

2. Add a workflow:

```yaml
name: schema-guard
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  guard:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: Tecwiz/schema-change-guard@v0.2.0
        # env:
        #   ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}   # only if summary: "true"
        # with:
        #   summary: "true"
        #   fail-on-rename: "true"
```

### Run it locally

```bash
pip install -e ".[dev]"
schema-guard compare old.schema.json new.schema.json --mode FULL
schema-guard compare old.avsc new.avsc --fail-on-rename --allow-rename "email_opt_in -> marketing_opt_in"
schema-guard check --base-ref origin/main
```

## Try the example

The [`example`](example) folder has two schemas and a small dbt project. The tests change them in a temporary
git repository and check the report end to end:

```bash
pytest -q
```

## Status

- Compatibility rules, dbt impact scan, report and CLI: tested (see CI).
- The Action runs itself on this repository's pull requests.
- Likely-rename rule: tested with real Avro reads (fastavro) and end to end in a temporary git repository.
  The `fail-on-rename` Action input is **untested** in a real pull request.
- Claude summary: **not yet run**; it needs an API key and is not part of CI.
- The dbt scan is static and heuristic. It does not run dbt, so heavily macro-generated SQL may be missed. The
  report says which models it found; treat an empty list as "none found", not "none affected".

## Licence

MIT. Built hands-on with agentic AI tools working under the rules in [`CLAUDE.md`](CLAUDE.md).
