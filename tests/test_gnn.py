"""IA 1 · GNN : gradients, apprentissage sur une ville fictive, commandes."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml
from typer.testing import CliRunner

from cascadelab.ai.gnn.entrainement import Reglages, entrainer, mesures, preparer, scenarios
from cascadelab.ai.gnn.fictif import ville_fictive
from cascadelab.ai.gnn.modele import GnnModel
from cascadelab.ai.gnn.reseau import Reseau
from cascadelab.cli import app
from cascadelab.core import Dependency, DependencyType, Failure, Layer, LocalEvent, Node, Scenario

FIXTURES = Path(__file__).parent / "fixtures" / "osm"
PHY = DependencyType.PHYSIQUE


def test_gradients_egaux_aux_differences_finies():
    nodes, deps = ville_fictive(hectares=10)
    d = preparer(nodes, deps)
    net = Reseau(d.statiques.shape[1] + 1, 3, 2, 4, graine=1)
    x = d.entrees([(0,), (5, 7)])
    rng = np.random.default_rng(0)
    y = (rng.random((len(d.ids), 2)) > 0.7).astype(float)
    m = np.ones_like(y)
    _, g = net.perte(d.graphe, x, y, m)
    for k in net.p:
        idx = tuple(int(rng.integers(0, s)) for s in net.p[k].shape)
        old, eps = net.p[k][idx], 1e-6
        net.p[k][idx] = old + eps
        lp, _ = net.perte(d.graphe, x, y, m)
        net.p[k][idx] = old - eps
        lm, _ = net.perte(d.graphe, x, y, m)
        net.p[k][idx] = old
        assert g[k][idx] == pytest.approx((lp - lm) / (2 * eps), rel=1e-4, abs=1e-9), k


def test_attributs_des_liens_redondance():
    n = [Node(i, Layer.ENERGIE, "substation", 6.6, 46.5) for i in "abch"]
    deps = [
        Dependency("a", "h", PHY, group="ht", min_sources=1),
        Dependency("b", "h", PHY, group="ht", min_sources=1),
        Dependency("c", "a", PHY, probability=0.5),
    ]
    d = preparer(n, deps)
    # [p, 1/n, θ/n] : groupe de 2 sources avec θ = 1, puis lien seul
    assert d.graphe.attrs.tolist() == [[1, 0.5, 0.5], [1, 0.5, 0.5], [0.5, 1, 1]]
    assert scenarios(d, 0, np.random.default_rng(0)) == [(0,), (1,), (2,)]


def test_exactitude_equilibree():
    y = np.array([[1.0], [0.0], [0.0], [0.0]])
    p = np.array([[0.9], [0.6], [0.1], [0.1]])
    r = mesures(p, y, np.ones_like(y))
    assert r["exactitude_equilibree"] == pytest.approx((1 + 2 / 3) / 2)
    assert r["exactitude"] == 0.75


def test_apprend_a_imiter_le_monte_carlo():
    nodes, deps = ville_fictive(hectares=20)
    r = Reglages(couches=[2], neurones=[16], n_paires=400, epoques=30)
    res = entrainer(nodes, deps, r)
    assert res.meta["test"]["exactitude_equilibree"] > 0.9
    assert res.meta["test"]["ms_gnn"] < res.meta["test"]["ms_monte_carlo"]


def test_modele_enregistre_puis_relu(tmp_path):
    nodes, deps = ville_fictive(hectares=5)
    r = Reglages(couches=[1], neurones=[8], n_paires=20, epoques=2)
    res = entrainer(nodes, deps, r, data_version="v1")
    res.reseau.enregistrer(tmp_path / "modele", res.meta)
    with pytest.raises(ValueError, match="graphe a changé"):
        GnnModel(nodes, deps, tmp_path / "modele", "v2")
    gnn = GnnModel(nodes, deps, tmp_path / "modele", "v1")
    impact = gnn.simulate(Scenario("s", "x", failures=(Failure("ht0"),)))
    assert impact.model == "gnn" and impact.failure_probability["ht0"] == 1.0
    assert all(p == 0 or p >= 0.5 for p in impact.failure_probability.values())
    with pytest.raises(ValueError, match="événement local"):
        gnn.simulate(Scenario("s", "x", events=(LocalEvent("feu", 6.6, 46.5, 100),)))


def test_commandes_entrainer_puis_simulate(tmp_path, monkeypatch):
    raw = tmp_path / "raw" / "lausanne" / "demo" / "osm"
    raw.mkdir(parents=True)
    for f in FIXTURES.glob("*.json"):
        shutil.copy(f, raw / f.name)
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    runner = CliRunner()
    assert runner.invoke(app, ["fetch", "--offline"]).exit_code == 0
    assert runner.invoke(app, ["liens"]).exit_code == 0
    sc = tmp_path / "sc.yaml"
    sc.write_text(
        yaml.safe_dump(
            {"name": "g", "city": "lausanne", "failures": [{"select": {"id": "osm:node/1"}}]}
        ),
        encoding="utf-8",
    )
    avant = runner.invoke(app, ["simulate", str(sc), "--model", "gnn"])
    assert avant.exit_code == 1 and "gnn entrainer" in avant.output
    out = runner.invoke(
        app, ["gnn", "entrainer", "--couches", "1", "--neurones", "8", "--epoques", "3"]
    )
    assert out.exit_code == 0, out.output
    assert "Test" in out.output and "Monte-Carlo" in out.output
    res = runner.invoke(app, ["simulate", str(sc), "--model", "gnn"])
    assert res.exit_code == 0, res.output
    sim = json.loads(
        (tmp_path / "processed" / "lausanne" / "demo" / "simulation.json").read_text("utf-8")
    )
    assert sim["model"] == "gnn" and sim["initial"] == ["osm:node/1"]
    assert runner.invoke(app, ["gnn", "etat"]).exit_code == 0
