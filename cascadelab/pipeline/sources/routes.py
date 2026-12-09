"""Réseau routier OpenStreetMap, pour la distance par la route.

Ce n'est pas une couche de sites : les routes ne deviennent pas des nœuds du graphe
des infrastructures. Elles servent seulement à mesurer la distance par la route des
règles `link_condition: distance_route` (`cascadelab/core/routes.py`).

Classes de routes : `routes_highway` dans `config/osm_tags.yaml` (Mühlhofer et al.
2023, Table C.1). Données brutes : `<raw_dir>/routes.json` (réponse Overpass).
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

from cascadelab.core.geo import EARTH_RADIUS_M, Zone
from cascadelab.core.routes import RoadGraph
from cascadelab.pipeline.sources.osm import DEFAULTS, _post_any, load_tag_config

log = logging.getLogger(__name__)

RAW_FILE = "routes.json"


def build_roads_query(zone: Zone, highways: list[str], timeout_s: int = 90) -> str:
    """Requête Overpass QL des routes de la zone (rectangle englobant), avec leurs nœuds."""
    bbox = zone.bbox()
    if bbox is None:  # cercle : carré qui le contient
        dlat = math.degrees(zone.radius_m / EARTH_RADIUS_M)
        dlon = dlat / math.cos(math.radians(zone.lat))
        bbox = zone.lon - dlon, zone.lat - dlat, zone.lon + dlon, zone.lat + dlat
    west, south, east, north = bbox
    pattern = "|".join(highways)
    return (
        f"[out:json][timeout:{timeout_s}];\n"
        f'way["highway"~"^({pattern})$"]({south:.6f},{west:.6f},{north:.6f},{east:.6f});\n'
        "out geom;\n"
    )


def parse_roads(data: dict[str, Any]) -> RoadGraph:
    """Graphe routier depuis une réponse Overpass `out geom` (chemins avec nœuds et géométrie)."""
    ways = (
        (el["nodes"], [(p["lon"], p["lat"]) for p in el["geometry"]])
        for el in data.get("elements", [])
        if el.get("type") == "way" and el.get("nodes") and el.get("geometry")
    )
    return RoadGraph.from_ways(ways)


def fetch_roads(zone: Zone, raw_dir: Path, settings: dict[str, Any] | None = None) -> None:
    """Télécharge les routes de la zone dans `raw_dir/routes.json`."""
    s = {**DEFAULTS, **(settings or {})}
    highways = load_tag_config()["routes_highway"]
    query = build_roads_query(zone, highways, s["timeout_s"])
    raw_dir.mkdir(parents=True, exist_ok=True)
    log.info("OSM · routes : requête Overpass en cours…")
    raw = _post_any(s["overpass_urls"], query, s["user_agent"], s["timeout_s"], s["retries"])
    json.loads(raw)  # vérifie que c'est du JSON
    (raw_dir / RAW_FILE).write_bytes(raw)
    (raw_dir / "routes.overpassql").write_text(query, encoding="utf-8")


def load_roads(raw_dir: Path) -> RoadGraph | None:
    """Graphe routier relu depuis `raw_dir/routes.json`, ou None s'il n'a pas été téléchargé."""
    path = raw_dir / RAW_FILE
    if not path.exists():
        return None
    return parse_roads(json.loads(path.read_text(encoding="utf-8")))
