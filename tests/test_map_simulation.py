"""Le dernier run est exporté pour la carte (data/processed/<ville>/<zone>/simulation.json)."""

import json
import shutil
from pathlib import Path

import yaml
from typer.testing import CliRunner

from cascadelab.cli import app

FIXTURES = Path(__file__).parent / "fixtures" / "osm"


def _prepare(tmp_path, monkeypatch):
    raw = tmp_path / "raw" / "lausanne" / "demo" / "osm"
    raw.mkdir(parents=True)
    for f in FIXTURES.glob("*.json"):
        shutil.copy(f, raw / f.name)
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    runner = CliRunner()
    assert runner.invoke(app, ["fetch", "--offline"]).exit_code == 0
    assert runner.invoke(app, ["liens"]).exit_code == 0
    return runner, tmp_path / "processed" / "lausanne" / "demo"


def _scenario(tmp_path, select):
    sc = {
        "name": "test-carte",
        "city": "lausanne",
        "failures": [{"select": select, "at_min": 0}],
        "n_runs": 50,
        "seed": 1,
    }
    path = tmp_path / "sc.yaml"
    path.write_text(yaml.safe_dump(sc), encoding="utf-8")
    return path


def test_simulate_exporte_le_run_pour_la_carte(tmp_path, monkeypatch):
    runner, folder = _prepare(tmp_path, monkeypatch)
    # tous les postes tombent : avec le N-1, les cliniques tombent aussi
    sc = _scenario(tmp_path, {"layer": "energie", "kind": "substation", "pick": "all"})
    result = runner.invoke(app, ["simulate", str(sc)])
    assert result.exit_code == 0, result.output
    sim = json.loads((folder / "simulation.json").read_text(encoding="utf-8"))
    assert sim["scenario"] == "test-carte" and sim["n_runs"] == 50
    assert set(sim["initial"]) >= {"osm:node/1", "osm:way/2"}
    assert sim["sites"]["osm:node/12"]["p"] == 1.0  # clinique fictive (fixture sans postes OFEN)
    assert sim["sites"]["osm:node/12"]["mode"] == "cascade"
    # liens de la cascade : mêmes identifiants que dependencies.geojson
    deps = json.loads((folder / "dependencies.geojson").read_text(encoding="utf-8"))
    ids = {f["id"] for f in deps["features"]}
    assert sim["links"] and set(sim["links"]) <= ids
    assert all(not lid.endswith("->osm:node/1") for lid in sim["links"])  # panne de départ


def test_une_clinique_en_n_tombe_avec_son_poste_le_plus_proche(tmp_path, monkeypatch):
    runner, folder = _prepare(tmp_path, monkeypatch)
    sc = _scenario(tmp_path, {"id": "osm:node/1"})
    assert runner.invoke(app, ["simulate", str(sc)]).exit_code == 0
    sim = json.loads((folder / "simulation.json").read_text(encoding="utf-8"))
    # simple raccordement (N) : un seul poste, pas de secours
    assert sim["sites"]["osm:node/12"]["mode"] == "cascade"


def test_simulation_perimee_effacee_par_fetch_et_liens(tmp_path, monkeypatch):
    runner, folder = _prepare(tmp_path, monkeypatch)
    sc = _scenario(tmp_path, {"layer": "energie", "kind": "substation", "pick": "all"})
    assert runner.invoke(app, ["simulate", str(sc)]).exit_code == 0
    assert (folder / "simulation.json").exists()
    assert runner.invoke(app, ["liens"]).exit_code == 0
    assert not (folder / "simulation.json").exists()
