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


def _carre(w, s, e, n):
    return [
        {"lon": w, "lat": s},
        {"lon": e, "lat": s},
        {"lon": e, "lat": n},
        {"lon": w, "lat": n},
        {"lon": w, "lat": s},
    ]  # noqa: E501


def _commune(id_, name, *bbox):
    return {
        "type": "relation",
        "id": id_,
        "tags": {"boundary": "administrative", "admin_level": "8", "name": name},
        "members": [{"type": "way", "role": "outer", "geometry": _carre(*bbox)}],
    }


LIEUX = {
    "elements": [
        _commune(10, "Lausanne", 6.60, 46.50, 6.70, 46.56),
        _commune(11, "Prilly", 6.55, 46.50, 6.60, 46.56),
        {
            "type": "node",
            "id": 2,
            "lat": 46.51,
            "lon": 6.63,
            "tags": {"place": "quarter", "name": "Sous-Gare"},
        },  # noqa: E501
        {
            "type": "node",
            "id": 4,
            "lat": 46.53,
            "lon": 6.59,
            "tags": {"place": "suburb", "name": "Prilly-Centre"},
        },  # noqa: E501
        {
            "type": "way",
            "id": 3,
            "tags": {"place": "suburb", "name": "Chailly"},
            "geometry": _carre(6.65, 46.52, 6.67, 46.54),
        },  # noqa: E501
    ]
}


def _site(id_, lon, lat, name=None, kind="substation", **tags):
    return Node(
        id=id_,
        layer=Layer.ENERGIE,
        kind=kind,
        lon=lon,
        lat=lat,
        name=name,
        source="osm",
        attrs=tags,
    )


def test_quartier_de_la_commune_du_site():
    communes, quartiers = load_places(LIEUX)
    assert quarter_of(6.631, 46.511, communes, quartiers) == "Sous-Gare"  # point, 1 km
    assert quarter_of(6.66, 46.53, communes, quartiers) == "Chailly"  # dans le contour
    # à 900 m de Prilly-Centre mais dans Lausanne : jamais le nom d'une autre commune
    assert quarter_of(6.601, 46.53, communes, quartiers) == "Lausanne"
    assert quarter_of(6.585, 46.53, communes, quartiers) == "Prilly-Centre"
    assert quarter_of(9.0, 47.0, communes, quartiers) is None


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
    assert 'nwr["place"~"^(suburb|quarter)$"]["name"]' in q and "out geom" in q
    assert '["admin_level"="8"]' in q


def test_noms_generiques_regle_id(tmp_path):
    """Nom OSM générique (règle de l'éditeur iD) : nommé comme un site sans nom."""
    (tmp_path / "quartiers.json").write_text(json.dumps(LIEUX), encoding="utf-8")
    nodes = [
        _site("osm/a", 6.631, 46.511, name="Umspannwerk"),  # preset de
        _site("osm/b", 6.632, 46.511, name="Sous-station"),  # preset fr
        _site("osm/c", 6.630, 46.511, name="Unterwerk Engehalde"),  # nom propre
        _site("osm/d", 6.66, 46.53, name="Polizia", kind="police"),  # motif NSI
        _site("osm/e", 6.66, 46.53, name="Hospital", kind="hospital", amenity="hospital"),
        _site("osm/f", 6.661, 46.53, name="Umspannwerk", wikidata="Q1"),  # comme iD : gardé
    ]
    out = {n.id: n.attrs for n in name_by_quarter(nodes, tmp_path)}
    assert out["osm/a"]["nom"] == "Poste — Sous-Gare 1"
    assert out["osm/a"]["nom_osm"] == "Umspannwerk"
    assert out["osm/a"]["nom_origine"] == "déduit"
    assert out["osm/b"]["nom"] == "Poste — Sous-Gare 2"
    assert out["osm/c"]["nom"] == "Unterwerk Engehalde"
    assert "nom_osm" not in out["osm/c"]
    assert out["osm/d"]["nom"] == "Police — Chailly"
    assert out["osm/e"]["nom"] == "Hôpital — Chailly"
    assert out["osm/f"]["nom"] == "Umspannwerk"
