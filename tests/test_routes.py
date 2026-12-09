"""Réseau routier et distance par la route (Mühlhofer et al. 2023, Table 1, annexe C.1.3).

Réseau fictif sur une ligne est-ouest à 46,5° N : 0,01° de longitude ≈ 766 m.
"""

import json

from cascadelab.core.config import load_city, load_dependency_rules
from cascadelab.core.geo import Zone
from cascadelab.core.model import Layer, Node
from cascadelab.core.routes import RoadGraph
from cascadelab.pipeline.dependencies import apply_rule
from cascadelab.pipeline.run import road_buffer
from cascadelab.pipeline.sources.routes import build_roads_query, load_roads, parse_roads

LAT = 46.5


def overpass(*ways):
    """Réponse Overpass `out geom` : chaque chemin = liste de (id, lon, lat)."""
    return {
        "elements": [
            {
                "type": "way",
                "id": i,
                "nodes": [n for n, _, _ in w],
                "geometry": [{"lon": lon, "lat": lat} for _, lon, lat in w],
                "tags": {"highway": "primary"},
            }
            for i, w in enumerate(ways)
        ]
    }


# Une route en U : 1 → 2 → 3 → 4, qui monte vers le nord puis redescend.
# 1 et 4 sont proches à vol d'oiseau (766 m) mais à ~3 km par la route.
U = overpass([(1, 6.60, LAT), (2, 6.60, LAT + 0.01), (3, 6.61, LAT + 0.01), (4, 6.61, LAT)])
# Une route droite à part, vers l'ouest, reliée au nœud 1.
OUEST = [(1, 6.60, LAT), (5, 6.59, LAT)]


def test_dijkstra_suit_la_route():
    g = parse_roads(U)
    d = g.lengths_from(1)
    assert d[1] == 0
    assert 2950 < d[4] < 3050  # 1 112 + 766 + 1 112 m environ
    assert 4 not in g.lengths_from(1, cutoff=2500)  # arrêté à D_max


def test_noeud_le_plus_proche():
    g = parse_roads(U)
    [(node, d)] = g.nearest([(6.6101, LAT)])
    assert node == 4 and d < 10


def test_chemins_relies_par_leurs_noeuds_communs():
    g = RoadGraph.from_ways(
        [([n for n, _, _ in OUEST], [(lon, lat) for _, lon, lat in OUEST])]
        + [([1, 2], [(6.60, LAT), (6.60, LAT + 0.01)])]
    )
    assert set(g.lengths_from(5)) == {1, 2, 5}


def test_regle_par_la_route_change_la_source_choisie():
    # Hôpital A tout près à vol d'oiseau mais loin par la route, hôpital B plus loin
    # à vol d'oiseau mais sur la même route que l'habitant.
    data = overpass(
        [(1, 6.60, LAT), (2, 6.60, LAT + 0.01), (3, 6.61, LAT + 0.01), (4, 6.61, LAT)],
        [(1, 6.60, LAT), (5, 6.585, LAT)],
    )
    roads = parse_roads(data)
    nodes = [
        Node("pop", Layer.POPULATION, "hectare", 6.60, LAT),
        Node("A", Layer.SANTE_SECOURS, "hospital", 6.61, LAT),
        Node("B", Layer.SANTE_SECOURS, "hospital", 6.585, LAT),
    ]
    regle = {
        "id": "r",
        "target": {"layer": "population"},
        "source": {"layer": "sante_secours", "kind": ["hospital"]},
        "link_condition": "distance_route",
        "max_distance_m": 100000,
        "n_links": 1,
        "type": "logique",
    }
    links, report = apply_rule(regle, nodes, roads)
    assert [lk.dependency.source for lk in links] == ["B"]
    assert 1100 < links[0].distance_m < 1200
    assert "par la route" in links[0].method
    # à vol d'oiseau, A serait choisi
    links, _ = apply_rule({**regle, "link_condition": "distance"}, nodes)
    assert [lk.dependency.source for lk in links] == ["A"]
    # au-delà de D_max par la route : pas de lien
    links, report = apply_rule({**regle, "max_distance_m": 1000}, nodes, roads)
    assert links == [] and report.unlinked == ("pop",)


def test_requete_overpass_des_routes():
    q = build_roads_query(Zone("c", LAT, 6.6, 1000), ["primary", "primary_link"])
    assert 'way["highway"~"^(primary|primary_link)$"]' in q
    assert "out geom;" in q


def test_routes_absentes(tmp_path):
    assert load_roads(tmp_path) is None
    (tmp_path / "routes.json").write_text(json.dumps(U), encoding="utf-8")
    assert len(load_roads(tmp_path)) == 4


def test_marge_des_routes():
    rules = load_dependency_rules()
    city = load_city("lausanne")
    assert road_buffer(rules, city) == 100000  # accès à l'hôpital par la route
    # sans la couche population, aucune règle par la route ne tourne
    city["layers"]["population"] = {"enabled": False}
    assert road_buffer(rules, city) is None


def test_routes_en_cache(tmp_path, monkeypatch):
    from cascadelab.pipeline.sources import routes

    calls = []

    def fake(urls, query, *a):
        calls.append(query)
        return json.dumps(U).encode()

    monkeypatch.setattr(routes, "_post_any", fake)
    zone = Zone("c", LAT, 6.6, 1000)
    routes.fetch_roads(zone, tmp_path)
    routes.fetch_roads(zone, tmp_path)  # même requête : pas de nouvel appel
    assert len(calls) == 1 and "[timeout:300]" in calls[0]
    routes.fetch_roads(zone.expanded(500), tmp_path)  # zone différente : nouvel appel
    assert len(calls) == 2
