"""Sites sans nom : rue OSM la plus proche (pipeline/sources/rues.py)."""

import json

from cascadelab.core.geo import Zone
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.sources.rues import build_streets_query, name_by_street

RUES = {
    "elements": [
        {
            "type": "way",
            "id": 1,
            "tags": {"highway": "residential", "name": "Rue du Bugnon"},
            "geometry": [{"lon": 6.640, "lat": 46.525}, {"lon": 6.644, "lat": 46.525}],
        },
        {
            "type": "way",
            "id": 2,
            "tags": {"highway": "residential", "name": "Avenue de Beaumont"},
            "geometry": [{"lon": 6.640, "lat": 46.530}, {"lon": 6.644, "lat": 46.530}],
        },
    ]
}


def _node(id_, lat, name=None, kind="substation"):
    return Node(id=id_, layer=Layer.ENERGIE, kind=kind, lon=6.642, lat=lat, name=name)


def test_le_site_sans_nom_prend_la_rue_la_plus_proche(tmp_path):
    (tmp_path / "rues.json").write_text(json.dumps(RUES), encoding="utf-8")
    nodes = [_node("a", 46.5252), _node("b", 46.5297), _node("c", 46.5252, name="Poste nommé")]
    a, b, c = name_by_street(nodes, tmp_path)
    assert a.attrs["rue_proche"] == "Rue du Bugnon"
    assert b.attrs["rue_proche"] == "Avenue de Beaumont"
    assert "rue_proche" not in c.attrs  # déjà nommé dans OSM


def test_sans_fichier_de_rues_rien_ne_change(tmp_path):
    nodes = [_node("a", 46.5252)]
    assert name_by_street(nodes, tmp_path) == nodes


def test_requete_des_rues_nommees():
    q = build_streets_query(Zone("demo", 46.5256, 6.6419, 1500))
    assert 'way["highway"]["name"]' in q and "out geom" in q
