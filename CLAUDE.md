# Working rules for AI assistants in this repository

This project was built with agentic AI tools working under these rules.

## Never

- Let a language model decide pass or fail. Rules decide; the optional summary only explains (ADR 0001).
- Loosen a compatibility rule to make a test pass.
- Put credentials or real company schemas in any file. Examples are fictional.
- Commit or push without being asked.

## Always

- Add a test with a before and after schema for every new rule.
- Run `ruff check .`, `ruff format --check .` and `pytest` after changes and report the results.
- Record a new or changed design decision in `docs/adr`.
- Mark anything not tested against a real system as untested in the README.

## Style

Plain British English, short sentences, no marketing language.
