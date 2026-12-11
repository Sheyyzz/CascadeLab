"""Zone « ville » : contour officiel de la commune (OSM), marge autour du bord, carte."""

import json
import shutil
from pathlib import Path

import pytest

from cascadelab.core.config import load_city
from cascadelab.core.geo import Zone, distance_to_segment_m, resolve_zone
from cascadelab.pipeline.run import fetch_city, read_nodes
from cascadelab.pipeline.sources.osm import (
    BOUNDARY_FILE,
    build_boundary_query,
    build_query,
    parse_boundary,
)

FIXTURES = Path(__file__).parent / "fixtures" / "osm"
SQUARE = [[(6.62, 46.51), (6.66, 46.51), (6.66, 46.54), (6.62, 46.54), (6.62, 46.51)]]
VILLE = Zone("Lausanne", osm_name="Lausanne", admin_level=8, outline=(SQUARE,))


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    raw = tmp_path / "raw" / "lausanne" / "ville" / "osm"
    raw.mkdir(parents=True)
    for name in ("energie.json", "sante_secours.json", "eau.json"):
        shutil.copy(FIXTURES / name, raw / name)
    shutil.copy(FIXTURES / "contour_ville.json", raw / BOUNDARY_FILE)
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    return tmp_path


def test_distance_au_segment():
    # point à 0,001° de latitude au nord d'un segment est-ouest : ≈ 111 m
    d = distance_to_segment_m(6.64, 46.541, (6.62, 46.54), (6.66, 46.54))
    assert 110 < d < 112
    # au-delà de l'extrémité : distance au sommet
    assert distance_to_segment_m(6.62, 46.541, (6.63, 46.54), (6.66, 46.54)) > 700


def test_zone_contour_dedans_dehors_et_marge():
    assert VILLE.contains(6.64, 46.525)
    assert not VILLE.contains(6.64, 46.548)  # ~890 m au nord du bord
    assert VILLE.expanded(1000).contains(6.64, 46.548)
    assert not VILLE.expanded(500).contains(6.64, 46.548)
    assert not VILLE.expanded(3000).contains(6.75, 46.65)  # ~15 km


def test_zone_sans_contour_garde_l_ancien_comportement():
    zone = resolve_zone(load_city("lausanne"), "ville")
    assert zone.outline == () and zone.bbox() is None and zone.contains(0, 0)


def test_rectangle_englobant_elargi():
    west, south, east, north = VILLE.expanded(1000).bbox()
    assert west < 6.62 and east > 6.66 and south < 46.51 and north > 46.54
    assert 0.0089 < 46.51 - south < 0.0091  # 1 km ≈ 0,009° de latitude


def test_requete_overpass_contour_et_rectangle():
    q = build_boundary_query(VILLE)
    assert 'rel["boundary"="administrative"]["name"="Lausanne"]["admin_level"="8"];' in q
    assert "out geom;" in q
    q = build_query({"hospital": ["amenity=hospital"]}, VILLE)
    assert 'nwr["amenity"="hospital"](46.510000,6.620000,46.540000,6.660000);' in q
    assert "area" not in q


def test_requete_contour_limitee_au_pays():
    # deux communes « Montreux » au niveau 8 (Suisse et France) : le pays tranche
    q = build_boundary_query(Zone("Montreux", osm_name="Montreux", admin_level=8, country="CH"))
    assert 'area["ISO3166-1"="CH"]["admin_level"="2"]->.pays;' in q
    assert 'rel["boundary"="administrative"]["name"="Montreux"]["admin_level"="8"](area.pays);' in q


def test_contour_assemble_les_chemins():
    data = json.loads((FIXTURES / "contour_ville.json").read_text(encoding="utf-8"))
    (polygon,) = parse_boundary(data, VILLE)
    ring = polygon[0]
    assert ring[0] == ring[-1] and len(ring) == 5


def test_contour_absent_ou_ambigu():
    with pytest.raises(ValueError, match="introuvable"):
        parse_boundary({"elements": []}, VILLE)
    data = json.loads((FIXTURES / "contour_ville.json").read_text(encoding="utf-8"))
    twice = {"elements": data["elements"] + [{**data["elements"][0], "id": 200}]}
    with pytest.raises(ValueError, match="Plusieurs communes"):
        parse_boundary(twice, VILLE)


def test_fetch_ville_hors_ligne(data_dir):
    report = fetch_city(load_city("lausanne"), "ville", offline=True)
    ids = {n.id for n in report.nodes}
    assert "osm:node/3" not in ids  # à ~15 km : au-delà de la marge
    # poste à ~890 m au nord de la commune : gardé comme source des liens, hors zone
    assert report.outside[("energie", "substation")] == 1
    assert report.counts[("energie", "substation")] == 2
    assert report.counts[("sante_secours", "clinic")] == 1
    # le contour est écrit pour la carte et relu par `cascadelab liens`
    geo = json.loads(report.output.read_text(encoding="utf-8"))
    outline = geo["metadata"]["zone"]["outline"]
    assert outline["type"] == "MultiPolygon" and len(outline["coordinates"]) == 1
    _, zone, _ = read_nodes(report.output)
    assert zone is not None and zone.contains(6.64, 46.525) and not zone.contains(6.64, 46.548)


def test_fetch_ville_sans_contour_hors_ligne(data_dir):
    (data_dir / "raw" / "lausanne" / "ville" / "osm" / BOUNDARY_FILE).unlink()
    with pytest.raises(FileNotFoundError):
        fetch_city(load_city("lausanne"), "ville", offline=True)


def test_sans_zone_les_commandes_suivent_le_dernier_fetch(data_dir):
    from typer.testing import CliRunner

    from cascadelab.cli import app

    run = CliRunner().invoke
    assert run(app, ["fetch", "--zone", "ville", "--offline"]).exit_code == 0
    # sans --city ni --zone : même ville (lausanne par défaut) et même zone (ville)
    for args in (["liens"], ["build"], ["simulate", "scenarios/exemple-panne-poste.yaml"]):
        result = run(app, args)
        assert result.exit_code == 0, result.output
    folder = data_dir / "processed" / "lausanne"
    assert (folder / "ville" / "dependencies.geojson").exists()
    assert (folder / "ville" / "simulation.json").exists()
    assert not (folder / "demo").exists()
