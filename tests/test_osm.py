"""Source OSM et nettoyage, testés hors ligne sur des réponses Overpass fictives."""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cascadelab.cli import app
from cascadelab.core.config import load_city
from cascadelab.core.geo import Zone, distance_m, resolve_zone
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.clean import deduplicate
from cascadelab.pipeline.run import fetch_city
from cascadelab.pipeline.sources import REGISTRY, SourceRequest
from cascadelab.pipeline.sources.osm import OsmSource, build_query, classify, load_tag_config

FIXTURES = Path(__file__).parent / "fixtures" / "osm"
CHUV = Zone(name="test", lat=46.5256, lon=6.6419, radius_m=1500)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """Données brutes fictives copiées là où le pipeline les attend."""
    raw = tmp_path / "raw" / "lausanne" / "demo" / "osm"
    raw.mkdir(parents=True)
    for f in FIXTURES.glob("*.json"):
        shutil.copy(f, raw / f.name)
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    return tmp_path


def test_distance_un_degre_de_latitude():
    # 1° de latitude ≈ 111,2 km partout sur Terre
    assert 111_000 < distance_m(6.64, 46.0, 6.64, 47.0) < 111_400


def test_zone_demo_lausanne_autour_du_chuv():
    zone = resolve_zone(load_city("lausanne"), "demo")
    assert zone.is_circle and zone.radius_m == 1500
    assert zone.contains(6.6419, 46.5256)
    assert not zone.contains(6.6265, 46.5065)  # Ouchy, à environ 2,4 km, est hors du quartier


def test_zone_ville_utilise_la_zone_osm():
    zone = resolve_zone(load_city("lausanne"), "ville")
    assert (zone.osm_name, zone.admin_level) == ("Lausanne", 8)


def test_requete_overpass_cercle():
    kinds = load_tag_config()["energie"]
    q = build_query(kinds, CHUV)
    assert '["power"="substation"](around:1500,46.5256,6.6419);' in q
    assert q.startswith("[out:json]") and "out center tags;" in q


def test_requete_overpass_ville():
    q = build_query(
        {"hospital": ["amenity=hospital"]}, Zone("L", osm_name="Lausanne", admin_level=8)
    )
    assert 'area["name"="Lausanne"]["admin_level"="8"]->.zone;' in q
    assert 'nwr["amenity"="hospital"](area.zone);' in q


def test_classification_par_tags():
    kinds = load_tag_config()["sante_secours"]
    assert classify({"amenity": "hospital"}, kinds) == "hospital"
    assert classify({"healthcare": "clinic"}, kinds) == "clinic"
    assert classify({"amenity": "pharmacy"}, kinds) is None


def test_source_osm_enregistree():
    assert REGISTRY["osm"] is OsmSource


def test_parse_filtre_la_zone_et_les_types(data_dir):
    req = SourceRequest(
        city={},
        zone=CHUV,
        layers=(Layer.ENERGIE, Layer.SANTE_SECOURS),
        raw_dir=data_dir / "raw" / "lausanne" / "demo" / "osm",
    )
    nodes = {n.id: n for n in OsmSource().parse(req)}
    assert "osm:node/3" not in nodes  # hors du cercle
    assert "osm:node/14" not in nodes  # pharmacie : pas un type du modèle
    assert "osm:relation/15" not in nodes  # pas de coordonnées
    assert nodes["osm:way/2"].lat == 46.52  # centre d'un contour
    assert nodes["osm:node/1"].attrs["voltage"] == "125000"
    assert nodes["osm:way/10"].layer is Layer.SANTE_SECOURS


def test_dedoublonnage_garde_le_contour():
    a = Node(
        "osm:node/11",
        Layer.SANTE_SECOURS,
        "hospital",
        6.6421,
        46.5257,
        "Hopital Fictif",
        attrs={"osm_type": "node"},
    )
    b = Node(
        "osm:way/10",
        Layer.SANTE_SECOURS,
        "hospital",
        6.6419,
        46.5256,
        "Hôpital fictif",
        attrs={"osm_type": "way"},
    )
    c = Node(
        "osm:node/12",
        Layer.SANTE_SECOURS,
        "clinic",
        6.6420,
        46.5256,
        "Clinique",
        attrs={"osm_type": "node"},
    )
    out = {n.id: n for n in deduplicate([a, b, c])}
    assert set(out) == {"osm:way/10", "osm:node/12"}  # type différent : pas fusionné
    assert out["osm:way/10"].attrs["merged_ids"] == ["osm:node/11"]


def test_dedoublonnage_noms_differents_non_fusionnes():
    a = Node("1", Layer.ENERGIE, "substation", 6.64, 46.52, "Poste A")
    b = Node("2", Layer.ENERGIE, "substation", 6.64, 46.52, "Poste B")
    assert len(deduplicate([a, b])) == 2


def test_fetch_hors_ligne_ecrit_le_geojson(data_dir):
    report = fetch_city(load_city("lausanne"), "demo", offline=True)
    assert report.counts[("energie", "substation")] == 2
    assert report.counts[("sante_secours", "hospital")] == 1  # dédoublonné
    assert report.counts[("sante_secours", "fire_station")] == 1
    assert not report.warnings
    geo = json.loads(report.output.read_text(encoding="utf-8"))
    assert geo["type"] == "FeatureCollection"
    assert len(geo["features"]) == len(report.nodes) == 5


def test_fetch_appelle_overpass(data_dir, monkeypatch):
    calls = []

    def fake_post(url, query, user_agent, timeout_s, retries):
        calls.append(query)
        layer = "energie" if "power" in query else "sante_secours"
        return (FIXTURES / f"{layer}.json").read_bytes()

    monkeypatch.setattr("cascadelab.pipeline.sources.osm._post", fake_post)
    report = fetch_city(load_city("lausanne"), "demo")
    assert len(calls) == 2 and len(report.nodes) == 5


def test_cli_fetch_hors_ligne(data_dir):
    result = CliRunner().invoke(app, ["fetch", "--city", "lausanne", "--offline"])
    assert result.exit_code == 0, result.output
    assert "substation" in result.stdout and "nodes.geojson" in result.stdout


def test_passe_au_serveur_de_secours(monkeypatch):
    import urllib.error

    from cascadelab.pipeline.sources import osm

    tried = []

    def fake_post(url, query, user_agent, timeout_s, retries):
        tried.append(url)
        if "principal" in url:
            raise urllib.error.HTTPError(url, 502, "Bad Gateway", {}, None)
        return b'{"elements": []}'

    monkeypatch.setattr(osm, "_post", fake_post)
    out = osm._post_any(["https://principal/x", "https://secours/x"], "q", "ua", 1, 0)
    assert out == b'{"elements": []}'
    assert tried == ["https://principal/x", "https://secours/x"]
