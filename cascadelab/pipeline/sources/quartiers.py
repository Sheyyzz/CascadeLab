"""Quartiers des sites, pour les nommer et les coder.

Source des noms de quartier (clé `noms` de la config, choix de la personne, 11 déc. 2026) :
- `swissnames3d` (Suisse, par défaut) : sous-quartiers, quartiers et localités officiels de
  swisstopo (pipeline/sources/swissnames3d.py). Le site prend le sous-quartier, quartier
  ou partie de localité le plus proche dans sa commune, comme « le poste le plus proche »
  pour les liens, sinon la localité la plus proche ;
- `osm` (partout, et repli si swissNAMES3D manque) : lieux `place=suburb|quarter`, règle
  ci-dessous.

Règle de nommage (choix de la personne, 10 déc. 2026) :
- un site garde son nom officiel s'il en a un (OSM `name`, désignation OFEN, nom OFSP),
  sauf un nom OSM générique (« Umspannwerk », « Sous-station »…), repéré par la règle de
  l'éditeur iD (choix du 11 déc., voir `generic_name`) : il est gardé dans `nom_osm` ;
- sinon il s'appelle « Type — Quartier », avec un numéro s'il y en a plusieurs du même
  type dans le même quartier (« Poste — Sous-Gare 2 ») ;
- chaque site reçoit aussi un code court `TYP-QUA-NN` (ex. `PST-SOU-01`), affiché en petit
  dans la fiche et utilisé dans les fichiers et le cyber range.
Les numéros suivent l'ordre des identifiants d'origine : ils ne changent pas d'un fetch à
l'autre tant que les données sources ne changent pas.

Quartier d'un site, en deux temps, comme Nominatim construit l'adresse d'un point
(documentation Nominatim, « Place Ranking ») : chaque partie de l'adresse doit contenir
le point.
1. Commune : contour `boundary=administrative` du niveau de la commune (`admin_level` de
   la ville, 8 en Suisse) qui contient le site.
2. Quartier : lieux `place=suburb|quarter` d'OSM de cette même commune. Un lieu dessiné
   en surface couvre son contour ; un lieu dessiné en point couvre un cercle dont le
   rayon dépend de son rang (colonne « extent » de Nominatim : 2 km pour `suburb`,
   1 km pour `quarter`). On garde le plus fin (rang le plus haut), puis le plus proche.
Sans quartier, le site prend le nom de sa commune ; hors de toute commune connue :
« hors quartier ». Un site de Lausanne ne peut donc pas prendre le nom de Prilly.
Rangs : `settings/address-levels.json` de Nominatim (valeurs par défaut).
Ce n'est qu'un libellé : il n'entre dans aucun calcul.
Données brutes : `<raw_dir>/quartiers.json` (réponse Overpass, `out geom`).
"""

from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Any

from cascadelab.core.config import CONFIG_DIR
from cascadelab.core.geo import EARTH_RADIUS_M, Zone, distance_m
from cascadelab.core.gpkg import point_in_polygon
from cascadelab.core.model import Node
from cascadelab.pipeline.sources.osm import DEFAULTS, _post_any, outlines

log = logging.getLogger(__name__)

RAW_FILE = "quartiers.json"

# place → (rang Nominatim, rayon couvert par un point en m)
# Rangs : address-levels.json ; rayons : table « extent » de Nominatim (19 : 2 km, 20 : 1 km)
PLACES = {"suburb": (19, 2_000), "quarter": (20, 1_000)}
ADMIN_LEVEL = 8  # commune en Suisse (wiki OSM « Tag:boundary=administrative »)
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


GENERIC_FILE = CONFIG_DIR / "noms_generiques.json"


def generic_name(name: str, kind: str, attrs: dict[str, Any], rules: dict[str, Any]) -> bool:
    """Nom OSM générique, selon la validation « suspicious_name » de l'éditeur iD :
    nom égal à la clé ou à la valeur d'un tag (`amenity=hospital` → « hospital »), au nom
    ou à un alias du type d'objet (preset id-tagging-schema, « Umspannwerk »), ou à un
    motif générique de la name-suggestion-index. Comme iD, un site avec `wikidata` garde
    son nom. Sources et langues : config/noms_generiques.json."""
    if attrs.get("wikidata"):
        return False
    low = name.strip().lower()
    for key in rules["keys"]:
        val = attrs.get(key)
        if val and low in {key, key.replace("_", " "), val.lower(), val.lower().replace("_", " ")}:
            return True
    k = rules["kinds"].get(kind, {})
    if low in k.get("presets", []):
        return True
    return any(re.search(p, low, re.I) for p in [*k.get("nsi", []), *rules["generic_words"]])


def zone_bbox(zone: Zone) -> tuple[float, float, float, float]:
    """Rectangle englobant (ouest, sud, est, nord) ; pour un cercle, le carré qui le contient."""
    bbox = zone.bbox()
    if bbox is None:
        dlat = math.degrees(zone.radius_m / EARTH_RADIUS_M)
        dlon = dlat / math.cos(math.radians(zone.lat))
        bbox = zone.lon - dlon, zone.lat - dlat, zone.lon + dlon, zone.lat + dlat
    return bbox


def build_places_query(zone: Zone, timeout_s: int = 90) -> str:
    """Requête Overpass QL des communes et quartiers de la zone (rectangle englobant)."""
    west, south, east, north = zone_bbox(zone)
    box = f"({south:.6f},{west:.6f},{north:.6f},{east:.6f})"
    places = "|".join(PLACES)
    level = zone.admin_level or ADMIN_LEVEL
    return (
        f"[out:json][timeout:{timeout_s}];\n"
        f'(nwr["place"~"^({places})$"]["name"]{box};\n'
        f' rel["boundary"="administrative"]["admin_level"="{level}"]["name"]{box};);\n'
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


def load_places(data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(communes, quartiers) : nom, contour (surface) ou point + rayon, rang."""
    shapes = outlines(data)
    communes, quarters = [], []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        shape = shapes.get(f"{el['type']}/{el['id']}")
        if tags.get("boundary") == "administrative" and shape:
            communes.append({"name": tags["name"], "outline": shape})
        elif tags.get("place") in PLACES and tags.get("name"):
            rank, radius = PLACES[tags["place"]]
            place = {"name": tags["name"], "rank": rank}
            if shape:
                place["outline"] = shape
            elif "lat" in el:
                place.update(lon=el["lon"], lat=el["lat"], radius=radius)
            else:
                continue
            quarters.append(place)
    return communes, quarters


def _bbox(outline: list) -> tuple[float, float, float, float]:
    pts = [p for poly in outline for ring in poly for p in ring]
    return (
        min(p[0] for p in pts),
        min(p[1] for p in pts),
        max(p[0] for p in pts),
        max(p[1] for p in pts),
    )


def _inside(lon: float, lat: float, place: dict[str, Any]) -> bool:
    if "bbox" not in place:  # rectangle englobant, calculé une fois : test rapide d'abord
        place["bbox"] = _bbox(place["outline"])
    w, s, e, n = place["bbox"]
    if not (w <= lon <= e and s <= lat <= n):
        return False
    return any(point_in_polygon(lon, lat, poly) for poly in place["outline"])


def commune_of(lon: float, lat: float, communes: list[dict[str, Any]]) -> str | None:
    return next((c["name"] for c in communes if _inside(lon, lat, c)), None)


def quarter_of(
    lon: float, lat: float, communes: list[dict[str, Any]], quarters: list[dict[str, Any]]
) -> str | None:
    """Quartier de la commune du site qui le couvre (le plus fin, puis le plus proche),
    sinon le nom de la commune, sinon None."""
    commune = commune_of(lon, lat, communes)
    best = None
    for p in quarters:
        if "outline" in p:
            if not _inside(lon, lat, p):
                continue
            d = 0.0
        else:
            d = distance_m(lon, lat, p["lon"], p["lat"])
            if d > p["radius"]:
                continue
            if "commune" not in p:
                p["commune"] = commune_of(p["lon"], p["lat"], communes)
            if p["commune"] != commune:
                continue
        key = (-p["rank"], d)
        if best is None or key < best[0]:
            best = (key, p["name"])
    return best[1] if best else commune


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


def name_by_quarter(
    nodes: list[Node], raw_dir: Path, places: list[dict[str, Any]] | None = None
) -> list[Node]:
    """Ajoute à chaque site (sauf hectares) `quartier`, `code`, `nom` et `nom_origine`.

    `places` : quartiers d'une autre source (swissNAMES3D en Suisse) à la place des
    quartiers OSM ; les communes viennent toujours d'OSM."""
    path = raw_dir / RAW_FILE
    if not path.exists():
        log.warning(
            "Quartiers OSM absents (%s) : sites « hors quartier ». Lancer fetch en ligne.", path
        )
    communes, quarters = (
        load_places(json.loads(path.read_text("utf-8"))) if path.exists() else ([], [])
    )
    if places is not None:
        quarters = places
    sites = sorted((n for n in nodes if n.kind != "hectare"), key=lambda n: n.id)
    quarter = {n.id: quarter_of(n.lon, n.lat, communes, quarters) or HORS_QUARTIER for n in sites}
    abbr = {**abbreviations(set(quarter.values()) - {HORS_QUARTIER}), HORS_QUARTIER: "HQ"}

    rules = json.loads(GENERIC_FILE.read_text("utf-8"))
    official: dict[str, str | None] = {}
    generic: dict[str, str] = {}
    for n in sites:
        name = n.name or n.attrs.get("osm_name")
        is_osm = n.source == "osm" or not n.name
        if name and is_osm and generic_name(name, n.kind, n.attrs, rules):
            generic[n.id], name = name, None
        official[n.id] = name

    groups: dict[tuple[str, str], list[Node]] = defaultdict(list)
    for n in sites:
        groups[(n.kind, quarter[n.id])].append(n)
    extra: dict[str, dict[str, Any]] = {}
    for (kind, q), members in groups.items():
        code, short = TYPES.get(kind, (_letters(kind)[:3], kind))
        unnamed = [n for n in members if not official[n.id]]
        for i, n in enumerate(members, 1):
            nom = official[n.id] or f"{short} — {q}"
            if not official[n.id] and len(unnamed) > 1:
                nom += f" {unnamed.index(n) + 1}"
            extra[n.id] = {
                "quartier": q,
                "code": f"{code}-{abbr[q]}-{i:02d}",
                "nom": nom,
                "nom_origine": "officiel" if official[n.id] else "déduit",
            }
            if n.id in generic:
                extra[n.id]["nom_osm"] = generic[n.id]
    return [replace(n, attrs={**n.attrs, **extra[n.id]}) if n.id in extra else n for n in nodes]
