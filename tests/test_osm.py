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
from cascadelab.pipeline.sources.osm import (
    OsmSource,
    build_query,
    classify,
    haute_tension,
    load_tag_config,
    parse_elements,
    traction,
)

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
    assert len(geo["features"]) == len(report.nodes) == 9
    # eau : deux stations de pompage (eau potable, eaux usées) et un réservoir ;
    # le puits n'est pas un type retenu (config/osm_tags.yaml)
    assert report.counts[("eau", "water_pumping")] == 2
    assert report.counts[("eau", "water_reservoir")] == 1
    pumping = {f["id"]: f["properties"] for f in geo["features"]}["osm:node/20"]
    assert pumping["substance"] == "water"
    # poste à ~2,5 km du centre : hors du cercle de 1,5 km, mais dans la marge de
    # recherche des postes (D_max = 3 km), donc gardé et marqué hors zone
    assert report.outside[("energie", "substation")] == 1
    outside = [f for f in geo["features"] if f["properties"].get("hors_zone")]
    assert [f["id"] for f in outside] == ["osm:node/4"]


def test_marge_de_recherche_par_couche_source():
    from cascadelab.core.config import load_dependency_rules
    from cascadelab.pipeline.run import search_buffers

    buffers = search_buffers(load_dependency_rules(), load_city("lausanne"))
    # plus grand D_max des règles actives dont la cible est une couche active
    # (santé : 3 km ; l'eau, sans seuil, prend les postes cherchés pour les autres)
    assert buffers[Layer.ENERGIE] == 3000
    # hôpitaux : source de l'accès par la route de la population (100 km, Mühlhofer)
    assert buffers[Layer.SANTE_SECOURS] == 100000
    assert CHUV.expanded(3000).radius_m == 4500
    assert resolve_zone(load_city("lausanne"), "ville").expanded(3000).osm_name == "Lausanne"


def test_parse_garde_les_sources_proches_de_la_zone(data_dir):
    raw = data_dir / "raw" / "lausanne" / "demo" / "osm"
    req = SourceRequest({}, CHUV, (Layer.ENERGIE,), raw, buffers={Layer.ENERGIE: 3000})
    nodes = {n.id: n for n in OsmSource().parse(req)}
    assert nodes["osm:node/4"].attrs["hors_zone"] is True
    assert "hors_zone" not in nodes["osm:node/1"].attrs
    assert "osm:node/3" not in nodes  # à ~16 km : au-delà de la marge


def test_fetch_appelle_overpass(data_dir, monkeypatch):
    calls = []

    def fake_post(url, query, user_agent, timeout_s, retries):
        calls.append(query)
        layer = "energie" if "power" in query else "eau" if "man_made" in query else "sante_secours"
        return (FIXTURES / f"{layer}.json").read_bytes()

    monkeypatch.setattr("cascadelab.pipeline.sources.osm._post", fake_post)
    monkeypatch.setattr("cascadelab.pipeline.sources.ofen.OfenSource.fetch", lambda self, req: None)
    monkeypatch.setattr("cascadelab.pipeline.sources.ofs.OfsSource.fetch", lambda self, req: None)
    monkeypatch.setattr("cascadelab.pipeline.sources.routes.fetch_roads", lambda *a: None)
    monkeypatch.setattr("cascadelab.pipeline.sources.quartiers.fetch_places", lambda *a: None)
    monkeypatch.setattr("cascadelab.pipeline.sources.ofcom.OfcomSource.fetch", lambda s, r: None)
    monkeypatch.setattr("cascadelab.pipeline.sources.gtfs.GtfsSource.fetch", lambda self, req: None)
    report = fetch_city(load_city("lausanne"), "demo")
    assert len(calls) == 3 and len(report.nodes) == 9
    assert "around:4500" in calls[0]  # postes : zone + 3 km
    assert "around:101500" in calls[1]  # hôpitaux : zone + 100 km (accès par la route)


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


def test_eau_reliee_au_poste_le_plus_proche(data_dir):
    from cascadelab.pipeline.run import link_city

    fetch_city(load_city("lausanne"), "demo", offline=True)
    report = link_city(load_city("lausanne"), "demo")
    deps = [lk.dependency for lk in report.links]
    eau = {(d.source, d.target) for d in deps if d.target.startswith("osm:node/2")}
    # chaque station de pompage va à son poste le plus proche (Voronoï) ;
    # le réservoir (osm:way/21) n'a pas de règle
    assert eau == {("osm:way/2", "osm:node/20"), ("osm:node/1", "osm:node/22")}
    assert not any(d.target == "osm:way/21" for d in deps)


def test_poste_osm_haute_tension_par_ses_tags():
    """Tension OSM > 36 kV (seuil OFEN) ou substation=transmission ; jamais par le nom."""
    assert haute_tension({"voltage": "132000"})
    assert haute_tension({"voltage": "132000;16000"})  # poste qui transforme 132 → 16 kV
    assert haute_tension({"substation": "transmission"})
    assert not haute_tension({"voltage": "36000"})  # seuil OFEN : strictement supérieur
    assert not haute_tension({"voltage": "16000;400"})
    assert not haute_tension({"voltage": "medium"})
    assert not haute_tension({"name": "Unterwerk Engehalde"})  # le nom ne compte pas
    assert not haute_tension({})


def test_parse_marque_les_postes_osm_haute_tension():
    data = {
        "elements": [
            {
                "type": "way",
                "id": 1,
                "center": {"lat": 46.9, "lon": 7.4},
                "tags": {"power": "substation", "voltage": "132000;16000"},
            },
            {
                "type": "node",
                "id": 2,
                "lat": 46.9,
                "lon": 7.41,
                "tags": {"power": "substation", "voltage": "16000"},
            },
        ]
    }
    kinds = {"substation": ["power=substation"]}
    nodes = {n.id: n for n in parse_elements(data, Layer.ENERGIE, kinds, ["voltage"])}
    assert nodes["osm:way/1"].attrs["tension"] == "> 36 kV"
    assert "tension" not in nodes["osm:node/2"].attrs


def test_poste_de_traction_par_ses_tags():
    """Chemin de fer (16,7 Hz CFF, continu des trams) : hors réseau public 50 Hz."""
    assert traction({"substation": "traction"})
    assert traction({"frequency": "16.7"})
    assert traction({"frequency": "0"})  # courant continu
    assert not traction({"frequency": "50"})
    assert not traction({"frequency": "50;16.7"})  # poste mixte : garde le 50 Hz
    assert not traction({"voltage": "132000"})
    assert not traction({"operator": "SBB"})  # l'exploitant ne compte pas
    assert not traction({})


def test_parse_garde_les_postes_de_traction_marques():
    data = {
        "elements": [
            {
                "type": "node",
                "id": 1,
                "lat": 46.9,
                "lon": 7.4,
                "tags": {"power": "substation", "frequency": "16.7", "voltage": "132000"},
            }
        ]
    }
    kinds = {"substation": ["power=substation"]}
    (node,) = parse_elements(data, Layer.ENERGIE, kinds, [])
    assert node.attrs["reseau"] == "traction"
