"""End-to-end: synth -> run -> evaluate -> report through the CLI."""

import json
import shutil
from pathlib import Path

import pandas as pd
import pytest
import yaml

from linkage.cli import main

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def finished_run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("e2e")
    data = tmp / "data"
    assert main(["synth", "--out", str(data), "--population", "400", "--scale", "0.02"]) == 0
    cfg = yaml.safe_load((ROOT / "configs" / "demo.yaml").read_text(encoding="utf-8"))
    for src in cfg["sources"]:
        src["path"] = str(data / Path(src["path"]).name)
    cfg["truth"]["path"] = str(data / "ground_truth.csv")
    cfg["output_dir"] = str(tmp / "out")
    cfg["evaluation"] = {"clerical_sample_size": 20}
    path = tmp / "config.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert main(["run", "--config", str(path)]) == 0
    assert main(["evaluate", "--config", str(path)]) == 0
    assert main(["report", "--config", str(path)]) == 0
    return tmp / "out"


def test_outputs_exist(finished_run):
    for name in (
        "master_person_index.csv",
        "run_log.json",
        "metrics.json",
        "report.html",
        "subgroup_metrics.csv",
        "rule_table.csv",
        "model_probabilistic.json",
        "linked_content/health_visits.csv",
    ):
        assert (finished_run / name).exists(), name


def test_master_index_and_content_hold_no_identifiers(finished_run):
    mpi = pd.read_csv(finished_run / "master_person_index.csv")
    assert list(mpi.columns) == ["person_key", "source_dataset", "record_id"]
    content = pd.read_csv(finished_run / "linked_content" / "social_services.csv")
    for col in ("first_name", "last_name", "dob", "postal", "notes"):
        assert col not in content.columns
    assert content["person_key"].notna().all()


def test_run_log_is_complete(finished_run):
    log = json.loads((finished_run / "run_log.json").read_text())
    assert set(log["methods"]) == {
        "deterministic",
        "probabilistic",
        "probabilistic_extraction",
        "probabilistic_hmac",
    }
    assert log["config"]["seed"] == 42
    assert log["methods"]["probabilistic"]["parameters"]
    ev = log["evaluation"]["methods"]
    assert ev["probabilistic"]["recall"] > ev["deterministic"]["recall"]
    assert all(0.9 < m["precision"] <= 1 for m in ev.values())


def test_hashed_run_never_writes_plaintext_names(finished_run):
    model = (finished_run / "model_probabilistic_hmac.json").read_text()
    assert "jaro_winkler" not in model


def test_report_has_sections(finished_run):
    page = (finished_run / "report.html").read_text(encoding="utf-8")
    for heading in (
        "Summary",
        "Threshold trade-off",
        "Quality by subgroup",
        "Free-text extraction",
    ):
        assert heading in page


def test_run_is_reproducible(finished_run, tmp_path):
    # Same data and config, second run: identical links for every method.
    cfg = yaml.safe_load((finished_run.parent / "config.yaml").read_text())
    cfg["output_dir"] = str(tmp_path / "again")
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(cfg))
    assert main(["run", "--config", str(p)]) == 0
    for method in ("deterministic", "probabilistic", "probabilistic_extraction"):
        a = pd.read_csv(finished_run / f"links_{method}.csv")
        b = pd.read_csv(tmp_path / "again" / f"links_{method}.csv")
        pd.testing.assert_frame_equal(a, b)


def test_init_writes_valid_template(tmp_path, capsys):
    out = tmp_path / "linkage.yaml"
    assert main(["init", "--out", str(out)]) == 0
    assert main(["init", "--out", str(out)]) == 1  # refuses to overwrite
    from linkage.config import load_config

    cfg = load_config(out, check_files=False)
    assert cfg.primary_method == "probabilistic"


def test_cli_reports_config_errors(tmp_path, capsys):
    assert main(["run", "--config", str(tmp_path / "missing.yaml")]) == 2
    assert "Config file not found" in capsys.readouterr().err


def test_evaluate_before_run(tmp_path, capsys):
    shutil.copy(ROOT / "src" / "linkage" / "data" / "config_template.yaml", tmp_path / "c.yaml")
    text = (tmp_path / "c.yaml").read_text().replace("# truth:", "truth:")
    text = text.replace("#   path: data/truth.csv", "  path: t.csv")
    (tmp_path / "c.yaml").write_text(text)
    for f in ("data/program_a.csv", "data/program_b.csv", "t.csv"):
        (tmp_path / f).parent.mkdir(exist_ok=True)
        (tmp_path / f).write_text("x\n")
    assert main(["evaluate", "--config", str(tmp_path / "c.yaml")]) == 2
    assert "run_log.json" in capsys.readouterr().err
