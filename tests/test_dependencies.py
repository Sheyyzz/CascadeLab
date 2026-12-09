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
from cascadelab.core.geo import Zone
from cascadelab.core.model import Dependency, DependencyType, Layer, Node
from cascadelab.pipeline.dependencies import apply_rule, estimate_dependencies
from cascadelab.pipeline.dependencies.rules import check_rule, knn_confidence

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
        "confidence_max": 0.5,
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


def test_theta_plafonne_au_nombre_de_sources_trouvees():
    nodes = [poste("p1", 6.60), hopital("h", 6.61)]
    links, _ = apply_rule(regle(n_links="all", min_sources=3), nodes)
    assert links[0].dependency.min_sources == 1


def test_confiance_formule():
    assert knn_confidence(0.5, 100, float("inf")) == 0.5  # une seule source
    assert knn_confidence(0.5, 100, 400) == pytest.approx(0.375)  # 0,5 · (1 − 1/4)
    assert knn_confidence(0.5, 100, 100) == 0.0  # deux postes à égale distance


def test_confiance_basse_quand_deux_postes_sont_a_egale_distance():
    nodes = [poste("p1", 6.60), poste("p2", 6.62), hopital("h", 6.61)]
    links, _ = apply_rule(regle(), nodes)
    assert links[0].dependency.confidence == pytest.approx(0.0, abs=0.01)


def test_bord_de_zone_reduit_la_confiance():
    # zone de 1,5 km centrée sur le poste ; hôpital à ~1,1 km, donc à ~400 m du bord
    zone = Zone(name="z", lon=6.60, lat=LAT, radius_m=1500)
    nodes = [poste("p1", 6.60), hopital("h", 6.6145)]
    links, _ = apply_rule(regle(), nodes, zone)
    assert links[0].near_edge
    assert links[0].dependency.confidence == 0.0  # r_bord < d₁ : un poste hors zone peut gagner
    links, _ = apply_rule(regle(), nodes)  # sans zone : pas d'effet de bord
    assert not links[0].near_edge and links[0].dependency.confidence == 0.5


def test_resultat_deterministe():
    nodes = [poste("p1", 6.60), poste("p2", 6.62), hopital("h", 6.61)]
    assert apply_rule(regle(), nodes) == apply_rule(regle(), list(reversed(nodes)))


def test_distance_route_ignoree_avant_etape_2():
    links, report = apply_rule(regle(link_condition="distance_route"), [poste("p", 6.6)])
    assert links == [] and report.skipped


@pytest.mark.parametrize(
    "bad",
    [
        {"n_links": 0},
        {"min_sources": 3, "n_links": 2},
        {"link_condition": "voisin"},
        {"max_distance_m": -1},
        {"confidence_max": 2},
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
    assert 0 <= props["confidence"] <= 0.5
    assert geo["features"][0]["geometry"]["type"] == "LineString"


def test_cli_liens_sans_donnees(tmp_path, monkeypatch):
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(app, ["liens"])
    assert result.exit_code == 1


def test_regle_sans_donnees_source_ignoree_sans_alerte():
    links, report = apply_rule(regle(), [hopital("h", 6.6)])
    assert links == [] and report.skipped and report.unlinked == ()
