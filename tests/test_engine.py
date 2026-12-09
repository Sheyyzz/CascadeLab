"""Moteur de cascade : formules de Stergiopoulos et al. (2016) et Monte-Carlo."""

import json
import math
import shutil
from dataclasses import dataclass

import pytest
from typer.testing import CliRunner

from cascadelab.cli import app
from cascadelab.core import (
    Dependency,
    DependencyType,
    Failure,
    FailureMode,
    Layer,
    LocalEvent,
    Node,
    Scenario,
)
from cascadelab.core.config import ROOT, load_impact_conf
from cascadelab.engine.monte_carlo import MonteCarloModel, wilson_interval
from cascadelab.engine.risk import (
    Edge,
    ImpactProfile,
    dependency_risk_paths,
    impact_at,
    minutes_to_level,
)
from cascadelab.engine.scenario import scenario_from_dict
from cascadelab.graph.files import ParquetStore, data_version

PHY = DependencyType.PHYSIQUE


def node(i, layer=Layer.ENERGIE, kind="substation", lon=6.64, lat=46.52):
    return Node(i, layer, kind, lon, lat, name=i)


def scen(*ids, n_runs=2000, horizon=1440, seed=1, events=()):
    return Scenario(
        "test",
        "x",
        failures=tuple(Failure(i) for i in ids),
        events=events,
        n_runs=n_runs,
        horizon_min=horizon,
        seed=seed,
    )


# --- Stergiopoulos et al. (2016) ------------------------------------------


def test_echelle_de_temps():
    assert minutes_to_level(15) == 1
    assert minutes_to_level(60) == 2
    assert minutes_to_level(120) == 3  # entre 1 h et 3 h : classe 3, sans interpolation
    assert minutes_to_level(1440) == 5
    assert minutes_to_level(10**6) == 10


def test_croissance_de_l_impact():
    # I = 9, T = 4, t = 2
    assert impact_at(9, 4, "lent", 2) == pytest.approx(9 ** (2 / 4))  # I^(t/T) = 3
    assert impact_at(9, 4, "lineaire", 2) == pytest.approx(9 * 2 / 4)
    assert impact_at(9, 4, "rapide", 2) == pytest.approx(9 * math.log(2) / math.log(4))  # 4,5
    for g in ("lent", "lineaire", "rapide"):
        assert impact_at(9, 4, g, 4) == 9  # I(t) = I pour t ≥ T
        assert impact_at(9, 4, g, 7) == 9
    # croissance rapide au-dessus du linéaire, lente en dessous (t = 3)
    assert (
        impact_at(9, 4, "rapide", 3) > impact_at(9, 4, "lineaire", 3) > impact_at(9, 4, "lent", 3)
    )


def test_risque_cumule_d_un_chemin():
    """R = (∏ L) · I_dernier et DR = Σ des R des préfixes."""
    plein = ImpactProfile(
        impact=8, growth="lineaire", time_to_max=1
    )  # impact maximal tout de suite
    profils = {"a": plein, "b": ImpactProfile(4, "lineaire", 1), "c": plein}
    edges = [Edge("a", "b", 0.5, 0), Edge("b", "c", 0.4, 0)]
    paths = {p.path: p for p in dependency_risk_paths({"a": 0}, edges, profils, at_min=60)}
    ab, abc = paths[("a", "b")], paths[("a", "b", "c")]
    assert ab.risk == pytest.approx(0.5 * 4)
    assert abc.likelihood == pytest.approx(0.5 * 0.4)
    assert abc.risk == pytest.approx(0.5 * 0.4 * 8)
    assert abc.cumulative_risk == pytest.approx(0.5 * 4 + 0.5 * 0.4 * 8)


def test_impact_constant_sans_croissance():
    """Sans croissance renseignée : modèle statique de Kotzanikolaou (2013)."""
    p = ImpactProfile(9)
    assert p.at_minutes(1) == p.at_minutes(10_000) == 9
    assert p.at_minutes(-1) == 0  # avant la panne de départ
    lin = ImpactProfile(8, "lineaire", 4)
    assert lin.at_minutes(60) == pytest.approx(8 * 2 / 4)  # 1 h = classe 2


def test_profils_d_impact_valides():
    conf = load_impact_conf()
    model = MonteCarloModel([], [], conf)
    for kind, prof in model.profiles.items():
        assert 1 <= prof.impact <= 9, kind
        assert prof.source, f"{kind} : chaque valeur doit citer sa source"
        if prof.growth is not None:
            assert prof.time_to_max is not None and 1 <= prof.time_to_max <= 10, kind
            impact_at(prof.impact, prof.time_to_max, prof.growth, 1)  # croissance connue


# --- Monte-Carlo ----------------------------------------------------------


def test_wilson():
    lo, hi = wilson_interval(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-3) and hi == pytest.approx(0.5962, abs=1e-3)
    assert wilson_interval(0, 100)[0] == pytest.approx(0, abs=1e-12)


def test_cascade_deterministe_et_delais():
    nodes = [node("a"), node("b"), node("c")]
    deps = [Dependency("a", "b", PHY, delay_min=30), Dependency("b", "c", PHY, delay_min=60)]
    m = MonteCarloModel(nodes, deps)
    imp = m.simulate(scen("a", n_runs=10))
    assert imp.failure_probability == {"a": 1, "b": 1, "c": 1}
    assert imp.time_to_failure_min["c"] == 90
    assert imp.failure_mode["a"] is FailureMode.INITIALE
    assert imp.failure_mode["c"] is FailureMode.CASCADE
    # horizon plus court que le délai : c ne tombe pas
    assert m.simulate(scen("a", n_runs=10, horizon=60)).failure_probability["c"] == 0


def test_monte_carlo_retombe_sur_la_formule_exacte():
    """Losange a→b→d, a→c→d : P(d) = 1 − (1 − 0,5·0,6)² = 0,51."""
    nodes = [node(i) for i in "abcd"]
    deps = [
        Dependency("a", "b", PHY, probability=0.5),
        Dependency("a", "c", PHY, probability=0.5),
        Dependency("b", "d", PHY, probability=0.6),
        Dependency("c", "d", PHY, probability=0.6),
    ]
    imp = MonteCarloModel(nodes, deps).simulate(scen("a", n_runs=20000, seed=7))
    exact = 1 - (1 - 0.5 * 0.6) ** 2
    lo, hi = imp.confidence_95["d"]
    assert lo <= exact <= hi
    assert imp.failure_probability["d"] == pytest.approx(exact, abs=0.015)


def test_meme_graine_meme_resultat():
    nodes = [node(i) for i in "abc"]
    deps = [Dependency("a", "b", PHY, probability=0.3), Dependency("b", "c", PHY, probability=0.7)]
    m = MonteCarloModel(nodes, deps)
    assert m.simulate(scen("a", seed=3)).failure_probability == (
        m.simulate(scen("a", seed=3)).failure_probability
    )
    assert m.simulate(scen("a", seed=None)).seed is not None  # graine tirée puis rendue


@dataclass(frozen=True)
class GroupedDependency(Dependency):
    """Mêmes champs que ceux ajoutés par l'estimation des liens (tâche 3)."""

    group: str | None = None
    min_sources: int = 1


def test_redondance_mühlhofer():
    """c a deux sources redondantes : il tombe seulement si les deux tombent."""
    nodes = [node("a"), node("b"), node("c", Layer.SANTE_SECOURS, "hospital")]
    deps = [
        GroupedDependency("a", "c", PHY, delay_min=10, group="g", min_sources=1),
        GroupedDependency("b", "c", PHY, delay_min=40, group="g", min_sources=1),
    ]
    m = MonteCarloModel(nodes, deps)
    assert m.simulate(scen("a", n_runs=10)).failure_probability["c"] == 0
    both = m.simulate(scen("a", "b", n_runs=10))
    assert both.failure_probability["c"] == 1
    assert both.time_to_failure_min["c"] == 40  # quand la dernière source tombe


def test_moins_de_sources_que_theta_hors_service_au_depart():
    """Mühlhofer et al. (2023), annexe A : θ = 2 mais une seule source trouvée."""
    nodes = [node("a"), node("b"), node("c", Layer.SANTE_SECOURS, "hospital")]
    deps = [GroupedDependency("a", "c", PHY, group="g", min_sources=2)]
    imp = MonteCarloModel(nodes, deps).simulate(scen("b", n_runs=10))
    assert imp.out_of_service_at_start == ["c"]
    assert imp.failure_probability["c"] == 1
    assert imp.failure_probability["a"] == 0


def test_evenement_local_cause_commune():
    near, far = node("p", lon=6.6400), node("q", lon=6.7000)
    ev = LocalEvent("incendie", lon=6.6401, lat=46.52, radius_m=100, probability=1.0)
    imp = MonteCarloModel([near, far], []).simulate(scen(n_runs=10, events=(ev,)))
    assert imp.failure_probability == {"p": 1, "q": 0}
    assert imp.failure_mode["p"] is FailureMode.CAUSE_COMMUNE


def test_selecteur_most_connected():
    nodes = [node("p1"), node("p2"), node("h", Layer.SANTE_SECOURS, "hospital")]
    deps = [Dependency("p2", "h", PHY)]
    raw = {
        "name": "t",
        "failures": [{"select": {"layer": "energie", "kind": "substation"}}],
        "seed": 1,
    }
    sc = scenario_from_dict(raw, nodes, deps)
    assert [f.node_id for f in sc.failures] == ["p2"]
    sc_all = scenario_from_dict(
        {**raw, "failures": [{"select": {"kind": "substation", "pick": "all"}}]}, nodes, deps
    )
    assert len(sc_all.failures) == 2


# --- Graphe Parquet et commande de bout en bout ----------------------------


def test_parquet_aller_retour(tmp_path):
    nodes = [node("a"), Node("h", Layer.SANTE_SECOURS, "hospital", 6.6, 46.5, attrs={"beds": 1})]
    deps = [Dependency("a", "h", PHY, probability=0.9, delay_min=30, rule="r")]
    store = ParquetStore(tmp_path)
    store.write(nodes, deps)
    assert store.nodes() == nodes
    assert store.dependencies() == deps
    assert data_version(nodes, deps) == data_version(nodes[::-1], deps)
    assert data_version(nodes, deps) != data_version(nodes, [])


def _write_demo(base):
    """Petit quartier synthétique : 2 postes, 1 hôpital, 1 clinique."""
    sites = [
        ("p1", "energie", "substation", 6.640, 46.525),
        ("p2", "energie", "substation", 6.650, 46.520),
        ("h1", "sante_secours", "hospital", 6.641, 46.526),
        ("c1", "sante_secours", "clinic", 6.645, 46.524),
    ]
    feats = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {"id": i, "layer": la, "kind": k, "name": i.upper(), "source": "test"},
        }
        for i, la, k, lon, lat in sites
    ]
    base.mkdir(parents=True)
    (base / "nodes.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": feats})
    )
    links = [
        {"source": "p1", "target": "h1", "probability": 0.9, "delay_min": 30},
        {"source": "p1", "target": "c1", "probability": 0.9, "delay_min": 30},
    ]
    dep_feats = [
        {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 1]]},
            "properties": {
                **lk,
                "type": "physique",
                "effect": "panne",
                "states": ["normal"],
                "rule": "sante-depend-poste-proche",
                "estimated": True,
                "confidence": 0.3,  # champ que cette version ignore sans erreur
            },
        }
        for lk in links
    ]
    (base / "dependencies.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": dep_feats})
    )


def test_commande_simulate_de_bout_en_bout(tmp_path, monkeypatch):
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    _write_demo(tmp_path / "processed" / "lausanne" / "demo")
    runner = CliRunner()
    res = runner.invoke(app, ["build", "--city", "lausanne"])
    assert res.exit_code == 0, res.output
    assert "4 sites, 2 liens" in res.output

    res = runner.invoke(
        app, ["simulate", str(ROOT / "scenarios" / "exemple-panne-poste.yaml"), "--runs", "500"]
    )
    assert res.exit_code == 0, res.output
    assert "H1 (hospital)" in res.output
    (run_dir,) = (tmp_path / "runs").iterdir()
    impact = json.loads((run_dir / "impact.json").read_text())
    assert impact["failure_probability"]["p1"] == 1  # p1 est le poste le plus relié
    assert impact["failure_probability"]["p2"] == 0
    assert 0.8 < impact["failure_probability"]["h1"] < 1
    # le poste reprend la durée publiée par l'ElCom (CAIDI ≈ 55,6 min)
    assert "ElCom" in res.output
    assert impact["restored_at_min"]["p1"] == pytest.approx(10 / 0.18)
    meta = json.loads((run_dir / "run.json").read_text())
    assert meta["seed"] == 42 and len(meta["data_version"]) == 12


def test_scenario_de_demo_etape2(tmp_path, monkeypatch):
    """Le scénario de la démo (docs/demo-etape2.md) tourne et redonne le même run."""
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    _write_demo(tmp_path / "processed" / "lausanne" / "demo")
    runner = CliRunner()
    assert runner.invoke(app, ["build", "--city", "lausanne"]).exit_code == 0
    demo = str(ROOT / "scenarios" / "demo-etape2.yaml")
    sorties = []
    for _ in range(2):
        res = runner.invoke(app, ["simulate", demo, "--runs", "200"])
        assert res.exit_code == 0, res.output
        assert "ElCom" in res.output  # durée de panne publiée, pas inventée
        sorties.append(res.output.split("\nRun :")[0].split(" ms\n", 1)[1])
        shutil.rmtree(tmp_path / "runs")  # un run par seconde et par scénario
    assert sorties[0] == sorties[1]  # graine fixe : même résultat


# --- Durées de panne et remise en service (docs/moteur.md § 3) -------------


def test_caidi_elcom_depuis_la_config():
    from cascadelab.core.config import load_repair_conf
    from cascadelab.engine.reparation import caidi, load_repair_defaults

    assert caidi(10, 0.18) == pytest.approx(55.56, abs=0.01)
    (rd,) = load_repair_defaults(load_repair_conf(), "CH")
    assert rd.layers == {"energie"}
    assert rd.duration_min == pytest.approx(10 / 0.18)
    assert rd.low_min == pytest.approx(9.5 / 0.185)  # arrondi de publication
    assert rd.high_min == pytest.approx(10.5 / 0.175)
    assert rd.source and rd.url
    assert load_repair_defaults(load_repair_conf(), "XX") == []  # pas de valeur inventée


def test_duree_par_defaut_seulement_pour_l_electricite():
    from cascadelab.core.config import load_repair_conf
    from cascadelab.engine.reparation import load_repair_defaults

    rd = load_repair_defaults(load_repair_conf(), "CH")
    nodes = [node("p"), node("h", Layer.SANTE_SECOURS, "hospital")]
    raw = {
        "name": "t",
        "failures": [
            {"select": {"id": "p"}},
            {"select": {"id": "h"}},
        ],
    }
    sc = scenario_from_dict(raw, nodes, [], repair_defaults=rd)
    by_id = {f.node_id: f for f in sc.failures}
    assert by_id["p"].duration_min == pytest.approx(10 / 0.18)
    assert "ElCom" in by_id["p"].duration_source
    assert by_id["h"].duration_min is None  # aucune durée publiée pour un hôpital
    raw["failures"][0]["duration_min"] = 2880
    raw["failures"][1]["duration_min"] = None
    sc = scenario_from_dict(raw, nodes, [], repair_defaults=rd)
    by_id = {f.node_id: f for f in sc.failures}
    assert by_id["p"].duration_min == 2880 and by_id["p"].duration_source == "scénario"
    assert by_id["h"].duration_min is None


def _scen_d(*failures, horizon=1440, events=()):
    return Scenario(
        "t", "x", failures=failures, events=events, n_runs=50, horizon_min=horizon, seed=3
    )


def test_retour_suit_la_source_avec_le_meme_delai():
    nodes = [node("a"), node("b"), node("c")]
    deps = [Dependency("a", "b", PHY, delay_min=10), Dependency("b", "c", PHY, delay_min=5)]
    imp = MonteCarloModel(nodes, deps).simulate(_scen_d(Failure("a", 0, duration_min=60)))
    assert imp.failure_probability == {"a": 1.0, "b": 1.0, "c": 1.0}
    assert imp.time_to_failure_min == {"a": 0, "b": 10, "c": 15}
    assert imp.restored_at_min == {"a": 60, "b": 70, "c": 75}
    assert imp.restored_share == {"a": 1.0, "b": 1.0, "c": 1.0}


def test_retour_apres_l_horizon_n_est_pas_compte():
    nodes = [node("a"), node("b")]
    deps = [Dependency("a", "b", PHY)]
    imp = MonteCarloModel(nodes, deps).simulate(
        _scen_d(Failure("a", 0, duration_min=2000), horizon=1440)
    )
    assert imp.failure_probability["b"] == 1.0
    assert imp.restored_at_min == {}
    assert imp.restored_share == {"a": 0.0, "b": 0.0}


def test_redondance_pannes_qui_ne_se_chevauchent_pas():
    # N-1 (θ = 1 sur 2) : les deux sources tombent, mais jamais en même temps.
    nodes = [node("a"), node("b"), node("h", Layer.SANTE_SECOURS, "hospital")]
    deps = [
        Dependency("a", "h", PHY, group="g", min_sources=1),
        Dependency("b", "h", PHY, group="g", min_sources=1),
    ]
    m = MonteCarloModel(nodes, deps)
    apart = m.simulate(
        _scen_d(Failure("a", 0, duration_min=55), Failure("b", 100, duration_min=55))
    )
    assert apart.failure_probability["h"] == 0.0
    overlap = m.simulate(
        _scen_d(Failure("a", 0, duration_min=55), Failure("b", 30, duration_min=55))
    )
    assert overlap.time_to_failure_min["h"] == 30
    assert overlap.restored_at_min["h"] == 55  # dès que a revient


def test_sans_duree_le_resultat_ne_change_pas():
    # Durées inconnues : le calcul pas à pas redonne exactement le calcul vectorisé.
    from cascadelab.engine.monte_carlo import MonteCarloModel as M

    nodes = [node(x) for x in "abcde"]
    deps = [
        Dependency("a", "b", PHY, probability=0.7, delay_min=10),
        Dependency("b", "c", PHY, probability=0.5, delay_min=20),
        Dependency("a", "d", PHY, group="g", min_sources=1, delay_min=5),
        Dependency("c", "d", PHY, group="g", min_sources=1, delay_min=5),
        Dependency("d", "e", PHY, probability=0.9),
    ]
    sc = _scen_d(Failure("a", 0))
    ref = M(nodes, deps).simulate(sc)
    # même tirage, en forçant le calcul pas à pas avec une durée infinie
    sc2 = _scen_d(Failure("a", 0, duration_min=float("inf")))
    pas = M(nodes, deps).simulate(sc2)
    assert pas.failure_probability == ref.failure_probability
    assert pas.time_to_failure_min == ref.time_to_failure_min
    assert pas.restored_at_min == {}


def test_evenement_local_avec_duree():
    nodes = [node("a"), node("b", lon=6.70)]
    deps = [Dependency("a", "b", PHY)]
    ev = LocalEvent("incendie", 6.64, 46.52, radius_m=100, at_min=5, duration_min=120)
    imp = MonteCarloModel(nodes, deps).simulate(_scen_d(events=(ev,)))
    assert imp.restored_at_min == {"a": 125, "b": 125}
