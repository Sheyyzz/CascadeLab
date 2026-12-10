"""Noms et codes des sites par quartier (pipeline/sources/quartiers.py)."""

import json

from cascadelab.core.geo import Zone
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.sources.quartiers import (
    abbreviations,
    build_places_query,
    load_places,
    name_by_quarter,
    quarter_of,
)

LIEUX = {
    "elements": [
        {
            "type": "node",
            "id": 1,
            "lat": 46.50,
            "lon": 6.60,
            "tags": {"place": "city", "name": "Lausanne"},
        },  # noqa: E501
        {
            "type": "node",
            "id": 2,
            "lat": 46.51,
            "lon": 6.63,
            "tags": {"place": "quarter", "name": "Sous-Gare"},
        },  # noqa: E501
        {
            "type": "way",
            "id": 3,
            "tags": {"place": "suburb", "name": "Chailly"},
            "geometry": [
                {"lon": 6.65, "lat": 46.52},
                {"lon": 6.67, "lat": 46.52},
                {"lon": 6.67, "lat": 46.54},
                {"lon": 6.65, "lat": 46.54},
                {"lon": 6.65, "lat": 46.52},
            ],
        },
    ]
}


def _site(id_, lon, lat, name=None, kind="substation"):
    return Node(id=id_, layer=Layer.ENERGIE, kind=kind, lon=lon, lat=lat, name=name)


def test_le_lieu_le_plus_fin_gagne():
    places = load_places(LIEUX)
    assert quarter_of(6.631, 46.511, places) == "Sous-Gare"  # quartier (1 km) plutôt que ville
    assert quarter_of(6.66, 46.53, places) == "Chailly"  # dans le contour
    assert quarter_of(6.60, 46.45, places) == "Lausanne"  # ville seule (15 km)
    assert quarter_of(9.0, 47.0, places) is None


def test_noms_numeros_et_codes(tmp_path):
    (tmp_path / "quartiers.json").write_text(json.dumps(LIEUX), encoding="utf-8")
    nodes = [
        _site("osm/b", 6.631, 46.511),
        _site("osm/a", 6.632, 46.511),
        _site("osm/c", 6.630, 46.511, name="Poste de la Gare"),
        _site("osm/d", 6.66, 46.53),
        _site("osm/e", 6.66, 46.53, kind="hospital", name="CHUV"),
        Node(id="ha/1", layer=Layer.POPULATION, kind="hectare", lon=6.63, lat=46.51),
    ]
    out = {n.id: n.attrs for n in name_by_quarter(nodes, tmp_path)}
    assert out["osm/a"]["nom"] == "Poste — Sous-Gare 1"  # ordre des identifiants
    assert out["osm/b"]["nom"] == "Poste — Sous-Gare 2"
    assert out["osm/c"]["nom"] == "Poste de la Gare" and out["osm/c"]["nom_origine"] == "officiel"
    assert out["osm/d"]["nom"] == "Poste — Chailly"  # seul : pas de numéro
    assert out["osm/a"]["nom_origine"] == "déduit"
    codes = [out[i]["code"] for i in ("osm/a", "osm/b", "osm/c")]
    assert codes == ["PST-SOU-01", "PST-SOU-02", "PST-SOU-03"]
    assert out["osm/e"]["code"] == "HOP-CHA-01"
    assert "code" not in out["ha/1"]


def test_sans_fichier_tout_est_hors_quartier(tmp_path):
    (n,) = name_by_quarter([_site("osm/a", 6.6, 46.5)], tmp_path)
    assert n.attrs["nom"] == "Poste — hors quartier" and n.attrs["code"] == "PST-HQ-01"


def test_codes_de_quartier_distincts():
    assert abbreviations({"Bellevaux", "Bellevue", "Ouchy"}) == {
        "Bellevaux": "BELLEVA",
        "Bellevue": "BELLEVU",
        "Ouchy": "OUC",
    }


def test_requete_des_lieux():
    q = build_places_query(Zone("demo", lat=46.5, lon=6.6, radius_m=1000))
    assert 'nwr["place"~"^(city|town|village|suburb|quarter)$"]["name"]' in q and "out geom" in q
