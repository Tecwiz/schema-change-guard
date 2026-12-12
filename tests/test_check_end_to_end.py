import json
import shutil
import subprocess
from pathlib import Path

from schema_guard.cli import main, run_check
from schema_guard.impact import find_impacts, scan_dbt_project

ROOT = Path(__file__).resolve().parents[1]


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(ROOT / "example", repo / "example")
    shutil.copy(ROOT / ".schema-guard.yml", repo / ".schema-guard.yml")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
    return repo


def test_impact_scan_follows_columns_and_refs():
    models = scan_dbt_project(ROOT / "example" / "dbt")
    impacts = find_impacts(models, "kafka.order_events", ["customer.id"])
    names = {i.model: i.direct for i in impacts}
    assert names == {"stg_order_events": True, "fct_orders": False, "dim_customer": False}


def test_unrelated_field_has_no_impact():
    models = scan_dbt_project(ROOT / "example" / "dbt")
    assert find_impacts(models, "kafka.order_events", ["not_a_field"]) == []


def test_check_compares_with_the_base_branch(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    breaking = (ROOT / "tests" / "fixtures" / "order_event_breaking.schema.json").read_text()
    (repo / "example" / "schemas" / "order_event.schema.json").write_text(breaking)
    monkeypatch.chdir(repo)

    results = run_check(Path(".schema-guard.yml"), "main")
    order = next(r for r in results if r.path.endswith("order_event.schema.json"))
    customer = next(r for r in results if r.path.endswith("customer.avsc"))
    assert order.breaking
    assert {i.model for i in order.impacts} >= {"stg_order_events", "fct_orders"}
    assert customer.changes == []

    out = tmp_path / "report.md"
    assert main(["check", "--base-ref", "main", "--output", str(out)]) == 1
    text = out.read_text()
    assert "Breaking schema change" in text and "stg_order_events" in text


def test_safe_change_passes(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    safe = json.loads((ROOT / "tests" / "fixtures" / "order_event_safe.schema.json").read_text())
    (repo / "example" / "schemas" / "order_event.schema.json").write_text(json.dumps(safe))
    monkeypatch.chdir(repo)
    assert main(["check", "--base-ref", "main"]) == 0
