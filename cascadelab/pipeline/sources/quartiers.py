"""Quartiers d'OpenStreetMap, pour nommer et coder les sites.

Règle de nommage (choix de la personne, 10 déc. 2026) :
- un site garde son nom officiel s'il en a un (OSM `name`, désignation OFEN, nom OFSP) ;
- sinon il s'appelle « Type — Quartier », avec un numéro s'il y en a plusieurs du même
  type dans le même quartier (« Poste — Sous-Gare 2 ») ;
- chaque site reçoit aussi un code court `TYP-QUA-NN` (ex. `PST-SOU-01`), affiché en petit
  dans la fiche et utilisé dans les fichiers et le cyber range.
Les numéros suivent l'ordre des identifiants d'origine : ils ne changent pas d'un fetch à
l'autre tant que les données sources ne changent pas.

Quartier d'un site : comme Nominatim construit l'adresse d'un point (documentation
Nominatim, « Place Ranking ») :
- lieux candidats : `place=city|town|village|suburb|quarter` d'OSM ;
- un lieu dessiné en surface couvre son contour ; un lieu dessiné en point couvre un
  cercle dont le rayon dépend de son rang (colonne « extent » de Nominatim) ;
- parmi les lieux qui couvrent le site, on garde le plus fin (rang le plus haut), puis le
  plus proche. Hors de tout lieu : « hors quartier ».
Rangs : `settings/address-levels.json` de Nominatim (valeurs par défaut, pas de règle
propre à la Suisse). Ce n'est qu'un libellé : il n'entre dans aucun calcul.
Données brutes : `<raw_dir>/quartiers.json` (réponse Overpass, `out geom`).
"""

from __future__ import annotations

import json
import logging
import math
import unicodedata
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Any

from cascadelab.core.geo import EARTH_RADIUS_M, Zone, distance_m
from cascadelab.core.gpkg import point_in_polygon
from cascadelab.core.model import Node
from cascadelab.pipeline.sources.osm import DEFAULTS, _post_any, outlines

log = logging.getLogger(__name__)

RAW_FILE = "quartiers.json"

# place → (rang Nominatim, rayon couvert par un point en m)
# Rangs : address-levels.json ; rayons : table « extent » de Nominatim
# (rang 16 : 15 km, 17-18 : 4 km, 19 : 2 km, 20 : 1 km).
PLACES = {
    "city": (16, 15_000),
    "town": (18, 4_000),
    "village": (19, 2_000),
    "suburb": (19, 2_000),
    "quarter": (20, 1_000),
}
HORS_QUARTIER = "hors quartier"

# type de site → (code, nom court affiché)
TYPES = {
    "substation": ("PST", "Poste"),
    "hospital": ("HOP", "Hôpital"),
    "clinic": ("CLI", "Clinique"),
    "police": ("POL", "Police"),
    "fire_station": ("CAS", "Caserne"),
    "ambulance_station": ("AMB", "Ambulances"),
    "water_pumping": ("POM", "Pompage"),
    "water_treatment": ("TRT", "Traitement d'eau"),
    "water_reservoir": ("RES", "Réservoir"),
    "antenna": ("ANT", "Antenne"),
    "metro_station": ("MET", "Métro"),
    "tram_stop": ("TRM", "Tram"),
    "bus_stop": ("BUS", "Bus"),
}


def build_places_query(zone: Zone, timeout_s: int = 90) -> str:
    """Requête Overpass QL des lieux nommés de la zone (rectangle englobant)."""
    bbox = zone.bbox()
    if bbox is None:  # cercle : carré qui le contient
        dlat = math.degrees(zone.radius_m / EARTH_RADIUS_M)
        dlon = dlat / math.cos(math.radians(zone.lat))
        bbox = zone.lon - dlon, zone.lat - dlat, zone.lon + dlon, zone.lat + dlat
    west, south, east, north = bbox
    places = "|".join(PLACES)
    return (
        f"[out:json][timeout:{timeout_s}];\n"
        f'nwr["place"~"^({places})$"]["name"]({south:.6f},{west:.6f},{north:.6f},{east:.6f});\n'
        "out geom;\n"
    )


def fetch_places(zone: Zone, raw_dir: Path, settings: dict[str, Any] | None = None) -> None:
    """Télécharge les lieux dans `raw_dir/quartiers.json` (gardé si la requête n'a pas changé)."""
    s = {**DEFAULTS, **(settings or {})}
    query = build_places_query(zone, s["timeout_s"])
    done = raw_dir / "quartiers.overpassql"
    if (raw_dir / RAW_FILE).exists() and done.exists() and done.read_text("utf-8") == query:
        log.info("OSM · quartiers : déjà téléchargés (%s), pas de nouvelle requête", raw_dir)
        return
    raw_dir.mkdir(parents=True, exist_ok=True)
    log.info("OSM · quartiers : requête Overpass en cours…")
    raw = _post_any(s["overpass_urls"], query, s["user_agent"], s["timeout_s"], s["retries"])
    json.loads(raw)  # vérifie que c'est du JSON
    (raw_dir / RAW_FILE).write_bytes(raw)
    done.write_text(query, encoding="utf-8")


def load_places(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Lieux : nom, rang, et contour (surface) ou point + rayon."""
    shapes = outlines(data)
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        if tags.get("place") not in PLACES or not tags.get("name"):
            continue
        rank, radius = PLACES[tags["place"]]
        place = {"name": tags["name"], "rank": rank}
        shape = shapes.get(f"{el['type']}/{el['id']}")
        if shape:
            place["outline"] = shape
        elif "lat" in el:
            place.update(lon=el["lon"], lat=el["lat"], radius=radius)
        else:
            continue
        out.append(place)
    return out


def quarter_of(lon: float, lat: float, places: list[dict[str, Any]]) -> str | None:
    """Lieu le plus fin qui couvre le point (puis le plus proche), ou None."""
    best = None
    for p in places:
        if "outline" in p:
            if not any(point_in_polygon(lon, lat, poly) for poly in p["outline"]):
                continue
            d = 0.0
        else:
            d = distance_m(lon, lat, p["lon"], p["lat"])
            if d > p["radius"]:
                continue
        key = (-p["rank"], d)
        if best is None or key < best[0]:
            best = (key, p["name"])
    return best[1] if best else None


def _letters(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return "".join(c for c in plain.upper() if c.isalpha()) or "X"


def abbreviations(quarters: set[str]) -> dict[str, str]:
    """Code de chaque quartier : 3 premières lettres, allongé tant que deux quartiers
    différents ont le même code (« Bellevaux » / « Bellevue » → BELLEVA / BELLEVU)."""
    out: dict[str, str] = {}
    for q in quarters:
        n = 3
        others = [_letters(o) for o in quarters if o != q]
        while any(o[:n] == _letters(q)[:n] for o in others) and n < len(_letters(q)):
            n += 1
        out[q] = _letters(q)[:n]
    return out


def name_by_quarter(nodes: list[Node], raw_dir: Path) -> list[Node]:
    """Ajoute à chaque site (sauf hectares) `quartier`, `code`, `nom` et `nom_origine`."""
    path = raw_dir / RAW_FILE
    if not path.exists():
        log.warning(
            "Quartiers OSM absents (%s) : sites « hors quartier ». Lancer fetch en ligne.", path
        )
    places = load_places(json.loads(path.read_text("utf-8"))) if path.exists() else []
    sites = sorted((n for n in nodes if n.kind != "hectare"), key=lambda n: n.id)
    quarter = {n.id: quarter_of(n.lon, n.lat, places) or HORS_QUARTIER for n in sites}
    abbr = {**abbreviations(set(quarter.values()) - {HORS_QUARTIER}), HORS_QUARTIER: "HQ"}

    groups: dict[tuple[str, str], list[Node]] = defaultdict(list)
    for n in sites:
        groups[(n.kind, quarter[n.id])].append(n)
    extra: dict[str, dict[str, Any]] = {}
    for (kind, q), members in groups.items():
        code, short = TYPES.get(kind, (_letters(kind)[:3], kind))
        unnamed = [n for n in members if not (n.name or n.attrs.get("osm_name"))]
        for i, n in enumerate(members, 1):
            official = n.name or n.attrs.get("osm_name")
            nom = official or f"{short} — {q}"
            if not official and len(unnamed) > 1:
                nom += f" {unnamed.index(n) + 1}"
            extra[n.id] = {
                "quartier": q,
                "code": f"{code}-{abbr[q]}-{i:02d}",
                "nom": nom,
                "nom_origine": "officiel" if official else "déduit",
            }
    return [replace(n, attrs={**n.attrs, **extra[n.id]}) if n.id in extra else n for n in nodes]
