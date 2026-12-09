"""Rues nommées d'OpenStreetMap, pour nommer les sites qui n'ont pas de nom.

Beaucoup de postes électriques n'ont pas de tag `name` dans OSM, et le jeu OFEN laisse
souvent la désignation vide. La carte les nommait tous « Poste électrique ». On note
donc pour chaque site sans nom la rue nommée OSM la plus proche (`rue_proche`) ;
la carte affiche « Poste — Rue du Bugnon » et signale que le nom est généré.

Ce n'est qu'un libellé d'affichage : il n'entre dans aucun calcul.
Données brutes : `<raw_dir>/rues.json` (réponse Overpass, chemins `highway` nommés).
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from cascadelab.core.geo import EARTH_RADIUS_M, Zone
from cascadelab.core.model import Node
from cascadelab.pipeline.sources.osm import DEFAULTS, _post_any

log = logging.getLogger(__name__)

RAW_FILE = "rues.json"


def build_streets_query(zone: Zone, timeout_s: int = 90) -> str:
    """Requête Overpass QL des voies nommées de la zone (rectangle englobant)."""
    bbox = zone.bbox()
    if bbox is None:  # cercle : carré qui le contient
        dlat = math.degrees(zone.radius_m / EARTH_RADIUS_M)
        dlon = dlat / math.cos(math.radians(zone.lat))
        bbox = zone.lon - dlon, zone.lat - dlat, zone.lon + dlon, zone.lat + dlat
    west, south, east, north = bbox
    return (
        f"[out:json][timeout:{timeout_s}];\n"
        f'way["highway"]["name"]({south:.6f},{west:.6f},{north:.6f},{east:.6f});\n'
        "out geom;\n"
    )


def fetch_streets(zone: Zone, raw_dir: Path, settings: dict[str, Any] | None = None) -> None:
    """Télécharge les rues nommées dans `raw_dir/rues.json` (gardé si la requête n'a pas changé)."""
    s = {**DEFAULTS, **(settings or {})}
    query = build_streets_query(zone, s["timeout_s"])
    done = raw_dir / "rues.overpassql"
    if (raw_dir / RAW_FILE).exists() and done.exists() and done.read_text("utf-8") == query:
        log.info("OSM · rues : déjà téléchargées (%s), pas de nouvelle requête", raw_dir)
        return
    raw_dir.mkdir(parents=True, exist_ok=True)
    log.info("OSM · rues nommées : requête Overpass en cours…")
    raw = _post_any(s["overpass_urls"], query, s["user_agent"], s["timeout_s"], s["retries"])
    json.loads(raw)  # vérifie que c'est du JSON
    (raw_dir / RAW_FILE).write_bytes(raw)
    done.write_text(query, encoding="utf-8")


def load_segments(raw_dir: Path) -> tuple[np.ndarray, list[str]] | None:
    """Segments des rues (lon_a, lat_a, lon_b, lat_b) et nom de chacun, ou None sans fichier."""
    path = raw_dir / RAW_FILE
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    segs: list[tuple[float, float, float, float]] = []
    names: list[str] = []
    for el in data.get("elements", []):
        name = (el.get("tags") or {}).get("name")
        pts = [(p["lon"], p["lat"]) for p in el.get("geometry") or []]
        if el.get("type") != "way" or not name or len(pts) < 2:
            continue
        for a, b in zip(pts, pts[1:], strict=False):
            segs.append((*a, *b))
            names.append(name)
    return np.array(segs, dtype=float).reshape(-1, 4), names


def nearest_street(lon: float, lat: float, segs: np.ndarray, names: list[str]) -> str | None:
    """Nom de la rue la plus proche du point (distance au segment, comme
    `core.geo.distance_to_segment_m` : projection équirectangulaire, Snyder 1987 p. 90)."""
    if not len(segs):
        return None
    k = math.radians(1) * EARTH_RADIUS_M
    cos0 = math.cos(math.radians(lat))
    ax, ay = (segs[:, 0] - lon) * k * cos0, (segs[:, 1] - lat) * k
    bx, by = (segs[:, 2] - lon) * k * cos0, (segs[:, 3] - lat) * k
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(length2 == 0, 0.0, np.clip(-(ax * dx + ay * dy) / length2, 0.0, 1.0))
    d = np.hypot(ax + t * dx, ay + t * dy)
    return names[int(np.argmin(d))]


def name_by_street(nodes: list[Node], raw_dir: Path) -> list[Node]:
    """Ajoute `rue_proche` aux sites sans nom (sauf les hectares de population)."""
    loaded = load_segments(raw_dir)
    if loaded is None:
        return nodes
    segs, names = loaded
    out = []
    for n in nodes:
        street = None
        if not (n.name or n.attrs.get("osm_name") or n.kind == "hectare"):
            street = nearest_street(n.lon, n.lat, segs, names)
        out.append(replace(n, attrs={**n.attrs, "rue_proche": street}) if street else n)
    return out
