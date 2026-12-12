"""Estimation automatique des liens (règles inspirées de Mühlhofer et al. 2023).

Sites fictifs sur une ligne est-ouest : 1° de longitude ≈ 76,6 km à 46,5° N,
donc 0,01° ≈ 766 m.
"""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cascadelab.cli import app
from cascadelab.core.config import load_dependency_rules
from cascadelab.core.model import Dependency, DependencyType, Layer, Node
from cascadelab.pipeline.dependencies import apply_rule, estimate_dependencies
from cascadelab.pipeline.dependencies.rules import check_rule

LAT = 46.5
FIXTURES = Path(__file__).parent / "fixtures" / "osm"


def poste(nid: str, lon: float) -> Node:
    return Node(nid, Layer.ENERGIE, "substation", lon, LAT)


def hopital(nid: str, lon: float) -> Node:
    return Node(nid, Layer.SANTE_SECOURS, "hospital", lon, LAT)


def regle(**kw):
    base = {
        "id": "test",
        "target": {"layer": "sante_secours", "kind": ["hospital"]},
        "source": {"layer": "energie", "kind": ["substation"]},
        "link_condition": "distance",
        "max_distance_m": 3000,
        "n_links": 1,
        "min_sources": 1,
        "type": "physique",
        "effect": "panne",
        "probability": 0.9,
        "delay_min": 30,
        "states": ["normal"],
    }
    return base | kw


def test_la_plus_proche():
    nodes = [poste("p1", 6.60), poste("p2", 6.63), hopital("h", 6.61)]
    links, report = apply_rule(regle(), nodes)
    assert [(lk.dependency.source, lk.dependency.target) for lk in links] == [("p1", "h")]
    assert report.links == 1 and not report.unlinked
    assert 700 < links[0].distance_m < 830


def test_pas_de_lien_au_dela_de_d_max():
    nodes = [poste("p1", 6.60), hopital("h", 6.65)]  # ~3,8 km
    links, report = apply_rule(regle(), nodes)
    assert links == [] and report.unlinked == ("h",)


def test_site_hors_zone_seulement_source():
    loin = Node("h2", Layer.SANTE_SECOURS, "hospital", 6.62, LAT, attrs={"hors_zone": True})
    links, report = apply_rule(regle(), [poste("p1", 6.60), hopital("h", 6.61), loin])
    assert [lk.dependency.target for lk in links] == ["h"] and report.targets == 1


def test_toutes_les_sources_proches_forment_un_groupe():
    nodes = [poste("p1", 6.60), poste("p2", 6.62), poste("loin", 6.70), hopital("h", 6.61)]
    links, _ = apply_rule(regle(n_links="all"), nodes)
    deps = [lk.dependency for lk in links]
    assert {d.source for d in deps} == {"p1", "p2"}
    assert {d.group for d in deps} == {"test:h"}
    assert all(d.min_sources == 1 for d in deps)


def test_k_plus_proches_et_seuil_theta():
    nodes = [poste(f"p{i}", 6.60 + i * 0.005) for i in range(4)] + [hopital("h", 6.60)]
    links, _ = apply_rule(regle(n_links=2, min_sources=2), nodes)
    assert [lk.dependency.source for lk in links] == ["p0", "p1"]
    assert [lk.rank for lk in links] == [1, 2]
    assert all(lk.dependency.min_sources == 2 for lk in links)


def test_theta_garde_tel_quel_meme_si_moins_de_sources():
    # Mühlhofer et al. : si M_jk < T_jk dès le départ, la cible est hors service ;
    # c'est au moteur de le constater, la règle ne change pas θ.
    nodes = [poste("p1", 6.60), hopital("h", 6.61)]
    links, _ = apply_rule(regle(n_links="all", min_sources=3), nodes)
    assert links[0].dependency.min_sources == 3


def test_resultat_deterministe():
    nodes = [poste("p1", 6.60), poste("p2", 6.62), hopital("h", 6.61)]
    assert apply_rule(regle(), nodes) == apply_rule(regle(), list(reversed(nodes)))


def test_distance_route_ignoree_sans_routes():
    links, report = apply_rule(regle(link_condition="distance_route"), [poste("p", 6.6)])
    assert links == [] and "routes absentes" in report.skipped


@pytest.mark.parametrize(
    "bad",
    [
        {"n_links": 0},
        {"min_sources": 3, "n_links": 2},
        {"link_condition": "voisin"},
        {"max_distance_m": -1},
    ],
)
def test_regle_invalide_refusee(bad):
    with pytest.raises(ValueError, match="Règle test"):
        check_rule(regle(**bad))


def test_regles_du_projet_valides_et_sans_proximite():
    for rule in load_dependency_rules():
        check_rule(rule)
        assert rule["type"] != DependencyType.GEOGRAPHIQUE


def test_nouveaux_champs_de_dependance_optionnels():
    dep = Dependency("a", "b", DependencyType.PHYSIQUE)
    assert dep.confidence is None and dep.group is None and dep.min_sources == 1
    assert all(
        lk.dependency.confidence is None
        for lk in apply_rule(regle(), [poste("p", 6.6), hopital("h", 6.61)])[0]
    )
    with pytest.raises(ValueError):
        Dependency("a", "b", DependencyType.PHYSIQUE, confidence=1.2)
    with pytest.raises(ValueError):
        Dependency("a", "b", DependencyType.PHYSIQUE, min_sources=0)


def test_regles_desactivees_ignorees():
    rules = [regle(), regle(id="off", enabled=False)]
    _, reports = estimate_dependencies([poste("p", 6.6), hopital("h", 6.61)], rules)
    assert [r.rule for r in reports] == ["test"]


def test_cli_liens_de_bout_en_bout(tmp_path, monkeypatch):
    raw = tmp_path / "raw" / "lausanne" / "demo" / "osm"
    raw.mkdir(parents=True)
    for f in FIXTURES.glob("*.json"):
        shutil.copy(f, raw / f.name)
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    runner = CliRunner()
    assert runner.invoke(app, ["fetch", "--offline"]).exit_code == 0
    result = runner.invoke(app, ["liens"])
    assert result.exit_code == 0, result.output
    out = tmp_path / "processed" / "lausanne" / "demo" / "dependencies.geojson"
    geo = json.loads(out.read_text(encoding="utf-8"))
    assert geo["features"]
    props = geo["features"][0]["properties"]
    # format lu par le moteur : champs de Dependency, valeurs des enums en chaînes
    assert props["type"] == "physique" and props["effect"] == "panne"
    assert props["states"] == ["normal"] and props["estimated"] is True
    assert props["confidence"] is None and props["origin"] == "estime"
    assert geo["features"][0]["geometry"]["type"] == "LineString"


def test_cli_liens_sans_donnees(tmp_path, monkeypatch):
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(app, ["liens"])
    assert result.exit_code == 1


def test_regle_sans_donnees_source_ignoree_sans_alerte():
    links, report = apply_rule(regle(), [hopital("h", 6.6)])
    assert links == [] and report.skipped and report.unlinked == ()


def test_regle_decrite_en_clair_avec_sa_source():
    links, _ = apply_rule(regle(), [poste("p", 6.6), hopital("h", 6.61)])
    assert "la plus proche" in links[0].method and "3 000 m" in links[0].method
    assert links[0].reference.startswith("Mühlhofer")
    links, _ = apply_rule(regle(n_links="all"), [poste("p", 6.6), hopital("h", 6.61)])
    assert links[0].method.startswith("toutes les sources")
    assert links[0].method.endswith("seulement si elles tombent toutes")


def test_filtre_sur_attribut_des_sources():
    """Hôpitaux reliés seulement aux postes > 36 kV (jeu OFEN), pas au poste de quartier."""
    ht = Node("ofen/1", Layer.ENERGIE, "substation", 6.63, LAT, attrs={"tension": "> 36 kV"})
    nodes = [poste("quartier", 6.605), ht, hopital("h", 6.60)]
    source = {"layer": "energie", "kind": ["substation"], "attrs": {"tension": "> 36 kV"}}
    links, _ = apply_rule(regle(source=source), nodes)
    assert [lk.dependency.source for lk in links] == ["ofen/1"]
    links, report = apply_rule(regle(source=source), [poste("quartier", 6.605), hopital("h", 6.60)])
    assert not links and "tension = > 36 kV" in report.skipped


def test_hopitaux_du_projet_relies_aux_postes_ofen():
    rule = next(r for r in load_dependency_rules() if r["target"]["kind"] == ["hospital"])
    assert rule["source"]["attrs"] == {"tension": "> 36 kV"}
    assert rule["n_links"] == 2 and rule["min_sources"] == 1


def test_regle_sans_seuil_prend_le_plus_proche_a_toute_distance():
    from cascadelab.pipeline.dependencies.rules import apply_rule, check_rule, describe

    rule = {
        "id": "sans-seuil",
        "target": {"layer": "eau", "kind": ["water_pumping"]},
        "source": {"layer": "energie", "kind": ["substation"]},
        "max_distance_m": None,
        "n_links": 1,
        "type": "physique",
    }
    nodes = [
        Node("p", Layer.EAU, "water_pumping", 6.60, 46.50),
        Node("loin", Layer.ENERGIE, "substation", 6.80, 46.50),  # ~15 km
        Node("tres-loin", Layer.ENERGIE, "substation", 7.00, 46.50),
    ]
    links, report = apply_rule(rule, nodes)
    assert [lk.dependency.source for lk in links] == ["loin"] and not report.unlinked
    assert describe(rule) == "la source la plus proche (zone de Voronoï)"
    with pytest.raises(ValueError, match="all"):
        check_rule({**rule, "n_links": "all"})


def test_postes_de_quartier_relies_au_poste_ht_le_plus_proche():
    """Une panne > 36 kV descend vers les postes de quartier (règle du projet)."""
    rule = next(r for r in load_dependency_rules() if r["id"] == "poste-quartier-depend-poste-ht")
    ht1 = Node("ofen/1", Layer.ENERGIE, "substation", 6.60, LAT, attrs={"tension": "> 36 kV"})
    ht2 = Node("ofen/2", Layer.ENERGIE, "substation", 6.70, LAT, attrs={"tension": "> 36 kV"})
    quartier = poste("osm/q", 6.62)
    links, report = apply_rule(rule, [ht1, ht2, quartier])
    # seul le poste de quartier est une cible, relié au poste > 36 kV le plus proche
    assert [(lk.dependency.source, lk.dependency.target) for lk in links] == [("ofen/1", "osm/q")]
    assert report.targets == 1 and "tension ≠ > 36 kV" not in (report.skipped or "")


def test_attrs_not_exclut_des_cibles():
    target = {"layer": "energie", "kind": ["substation"], "attrs_not": {"tension": "> 36 kV"}}
    source = {"layer": "energie", "kind": ["substation"], "attrs": {"tension": "> 36 kV"}}
    ht = Node("ofen/1", Layer.ENERGIE, "substation", 6.60, LAT, attrs={"tension": "> 36 kV"})
    _, report = apply_rule(regle(target=target, source=source), [ht])
    assert report.skipped and "tension ≠ > 36 kV" in report.skipped


def test_panne_ht_descend_jusqu_aux_habitants():
    """Poste > 36 kV en panne → poste de quartier → hectare (moteur, règles du projet)."""
    from cascadelab.core.model import Failure, Scenario
    from cascadelab.engine.monte_carlo import MonteCarloModel

    ht = Node("ofen/1", Layer.ENERGIE, "substation", 6.60, LAT, attrs={"tension": "> 36 kV"})
    quartier = poste("osm/q", 6.63)
    ha = Node("ha/1", Layer.POPULATION, "hectare", 6.631, LAT, attrs={"personnes": 10})
    rules = [
        r
        for r in load_dependency_rules()
        if r["id"] in ("poste-quartier-depend-poste-ht", "population-depend-poste-proche")
    ]
    links, _ = estimate_dependencies([ht, quartier, ha], rules)
    model = MonteCarloModel([ht, quartier, ha], [lk.dependency for lk in links])
    impact = model.simulate(Scenario("t", "x", failures=(Failure("ofen/1"),), n_runs=5, seed=1))
    assert impact.failure_probability["osm/q"] == 1.0
    assert impact.failure_probability["ha/1"] == 1.0


def test_repli_au_dela_du_seuil_relie_la_plus_proche():
    """Rien sous 3 km : repli sur la source la plus proche, lien marqué (Mühlhofer 2023, C.3)."""
    nodes = [poste("p1", 6.60), poste("p2", 6.72), hopital("h", 6.65)]  # ~3,8 km et ~5,4 km
    links, report = apply_rule(regle(repli=True, n_links=2), nodes)
    assert [lk.dependency.source for lk in links] == ["p1"]  # un seul, même avec k = 2
    assert links[0].repli and links[0].method.startswith("repli · au-delà de 3")
    assert links[0].dependency.min_sources == 1
    assert report.repli == ("h",) and not report.unlinked


def test_repli_inutile_si_une_source_est_sous_le_seuil():
    nodes = [poste("p1", 6.60), poste("p2", 6.70), hopital("h", 6.61)]
    links, report = apply_rule(regle(repli=True, n_links=2), nodes)
    assert [lk.dependency.source for lk in links] == ["p1"] and not links[0].repli
    assert report.repli == ()


def test_repli_refuse_par_la_route_ou_sans_seuil():
    with pytest.raises(ValueError, match="repli"):
        check_rule(regle(repli=True, link_condition="distance_route"))
    with pytest.raises(ValueError, match="repli"):
        check_rule(regle(repli=True, max_distance_m=None))


def test_regles_sante_et_secours_du_projet_ont_un_repli():
    ids = {r["id"] for r in load_dependency_rules() if r.get("repli")}
    assert {"clinique-depend-poste-proche", "secours-depend-poste-proche"} <= ids


def test_hopital_relie_aux_deux_postes_ht_les_plus_proches_sans_seuil():
    """Ex. Berne, Bümpliz : aucun poste > 36 kV sous 3 km, le N-1 est gardé."""
    rule = next(r for r in load_dependency_rules() if r["id"] == "hopital-depend-poste-ht")
    assert rule["max_distance_m"] is None and rule["n_links"] == 2 and not rule.get("repli")
    p1 = Node("ofen/1", Layer.ENERGIE, "substation", 6.70, LAT, attrs={"tension": "> 36 kV"})
    p2 = Node("ofen/2", Layer.ENERGIE, "substation", 6.80, LAT, attrs={"tension": "> 36 kV"})
    p3 = Node("ofen/3", Layer.ENERGIE, "substation", 6.90, LAT, attrs={"tension": "> 36 kV"})
    links, _ = apply_rule(rule, [p1, p2, p3, hopital("h", 6.60)])  # ~7,6 et ~15 km
    assert [lk.dependency.source for lk in links] == ["ofen/1", "ofen/2"]
    assert all(not lk.repli and lk.dependency.min_sources == 1 for lk in links)


def test_poste_osm_haute_tension_hors_regle_poste_quartier():
    """Ex. Berne : « Lastverteilerwerk Neubrück » (132 kV dans OSM, absent de l'OFEN)
    n'est pas un poste de quartier ; il alimente les postes de quartier proches."""
    rule = next(r for r in load_dependency_rules() if r["id"] == "poste-quartier-depend-poste-ht")
    ofen = Node("ofen/1", Layer.ENERGIE, "substation", 6.70, LAT, attrs={"tension": "> 36 kV"})
    ht_osm = Node(
        "osm:way/329659200",
        Layer.ENERGIE,
        "substation",
        6.60,
        LAT,
        attrs={"voltage": "132000", "tension": "> 36 kV"},
    )
    quartier = poste("osm/q", 6.61)
    links, report = apply_rule(rule, [ofen, ht_osm, quartier])
    assert [(lk.dependency.source, lk.dependency.target) for lk in links] == [
        ("osm:way/329659200", "osm/q")
    ]
    assert report.targets == 1


def test_poste_de_traction_n_alimente_aucun_site_civil():
    """Un poste CFF (16,7 Hz) n'est source d'aucune règle : hôpital, quartier, habitants."""
    rules = load_dependency_rules()
    cff = Node(
        "ofen/cff",
        Layer.ENERGIE,
        "substation",
        6.601,
        LAT,
        attrs={"tension": "> 36 kV", "reseau": "traction"},
    )
    ht = Node("ofen/1", Layer.ENERGIE, "substation", 6.70, LAT, attrs={"tension": "> 36 kV"})
    quartier = poste("osm/q", 6.602)
    ha = Node("ha/1", Layer.POPULATION, "hectare", 6.6015, LAT, attrs={"personnes": 10})
    links, _ = estimate_dependencies([cff, ht, quartier, hopital("h", 6.60), ha], rules)
    assert links and all(lk.dependency.source != "ofen/cff" for lk in links)
    assert all(lk.dependency.target != "ofen/cff" for lk in links)
