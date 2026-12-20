"""Likely renames: a remove plus an add that every compatibility mode allows (ADR 0003)."""

import io
import json
import shutil
from pathlib import Path

import fastavro
import pytest

from schema_guard.cli import main, run_check
from schema_guard.compat import compare, likely_renames
from schema_guard.schema_model import load_schema_file

ROOT = Path(__file__).resolve().parents[1]
BEFORE = ROOT / "example" / "schemas" / "customer.avsc"
RENAMED = ROOT / "tests" / "fixtures" / "customer_rename.avsc"
UNRELATED = ROOT / "tests" / "fixtures" / "customer_drop_and_unrelated_add.avsc"


@pytest.mark.parametrize("mode", ["BACKWARD", "FORWARD", "FULL"])
def test_rename_of_optional_field_is_compatible_in_every_mode(mode):
    old, new = load_schema_file(BEFORE), load_schema_file(RENAMED)
    changes = compare(old, new)
    assert not [c for c in changes if c.breaking(mode)]
    assert likely_renames(changes, old, new) == [("email_opt_in", "marketing_opt_in")]


def test_rename_loses_data_silently_with_real_avro_reads():
    """The registry passes it, and real reads in both directions give null with no error."""
    old = fastavro.parse_schema(json.loads(BEFORE.read_text()))
    new = fastavro.parse_schema(json.loads(RENAMED.read_text()))
    rec = {"customer_id": "c1", "signup_date": 19000, "segment": "VIP", "loyalty_points": 5}

    def read(writer, reader, record):
        buf = io.BytesIO()
        fastavro.schemaless_writer(buf, writer, record)
        buf.seek(0)
        return fastavro.schemaless_reader(buf, writer, reader)

    assert read(old, new, {**rec, "email_opt_in": True})["marketing_opt_in"] is None
    assert read(new, old, {**rec, "marketing_opt_in": True})["email_opt_in"] is None


def test_rename_warns_but_passes_by_default(capsys):
    assert main(["compare", str(BEFORE), str(RENAMED), "--mode", "FULL"]) == 0
    assert "looks like a rename" in capsys.readouterr().out


def test_fail_on_rename_fails_the_check(capsys):
    assert main(["compare", str(BEFORE), str(RENAMED), "--mode", "FULL", "--fail-on-rename"]) == 1
    out = capsys.readouterr().out
    assert "Likely rename needs sign-off" in out
    assert "`email_opt_in->marketing_opt_in`" in out


def test_signed_off_rename_passes():
    argv = [
        "compare",
        str(BEFORE),
        str(RENAMED),
        "--fail-on-rename",
        "--allow-rename",
        "email_opt_in -> marketing_opt_in",
    ]
    assert main(argv) == 0


def test_bad_sign_off_is_refused():
    with pytest.raises(SystemExit) as exc:
        main(["compare", str(BEFORE), str(RENAMED), "--fail-on-rename", "--allow-rename", "email_opt_in"])
    assert exc.value.code == 2


def test_different_types_are_not_flagged():
    old, new = load_schema_file(BEFORE), load_schema_file(UNRELATED)
    assert likely_renames(compare(old, new), old, new) == []
    assert main(["compare", str(BEFORE), str(UNRELATED), "--fail-on-rename"]) == 0


def test_check_fails_on_rename_from_config(tmp_path, monkeypatch):
    from test_check_end_to_end import git, make_repo

    repo = make_repo(tmp_path)
    cfg = repo / ".schema-guard.yml"
    cfg.write_text("fail_on_rename: true\n" + cfg.read_text())
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "config")
    shutil.copy(RENAMED, repo / "example" / "schemas" / "customer.avsc")
    monkeypatch.chdir(repo)
    results = run_check(Path(".schema-guard.yml"), "main")
    customer = next(r for r in results if r.path.endswith("customer.avsc"))
    assert customer.blocked_renames == [("email_opt_in", "marketing_opt_in")]
    assert main(["check", "--base-ref", "main"]) == 1


def test_check_accepts_rename_signed_off_in_config(tmp_path, monkeypatch):
    from test_check_end_to_end import git, make_repo

    repo = make_repo(tmp_path)
    cfg = repo / ".schema-guard.yml"
    text = cfg.read_text().replace(
        "    dbt_source: kafka.customers",
        "    dbt_source: kafka.customers\n    allowed_renames: ['email_opt_in -> marketing_opt_in']",
    )
    cfg.write_text("fail_on_rename: true\n" + text)
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "config")
    shutil.copy(RENAMED, repo / "example" / "schemas" / "customer.avsc")
    monkeypatch.chdir(repo)
    assert main(["check", "--base-ref", "main"]) == 0


def test_command_line_flag_turns_it_on_for_check(tmp_path, monkeypatch):
    from test_check_end_to_end import make_repo

    repo = make_repo(tmp_path)
    shutil.copy(RENAMED, repo / "example" / "schemas" / "customer.avsc")
    monkeypatch.chdir(repo)
    assert main(["check", "--base-ref", "main"]) == 0
    assert main(["check", "--base-ref", "main", "--fail-on-rename"]) == 1
