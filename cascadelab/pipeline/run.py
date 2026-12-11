"""Enchaînement du pipeline pour une ville : sources → nettoyage → fichiers.

    cascadelab fetch --city lausanne --zone demo

Sorties (hors git, voir data/README.md) :
- `data/raw/<ville>/<zone>/<source>/`        réponses brutes des sources
- `data/processed/<ville>/<zone>/nodes.geojson`  nœuds nettoyés, lisibles dans
  n'importe quel outil SIG (QGIS, geojson.io…)
"""

from __future__ import annotations

import json
import logging
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cascadelab.core.config import ROOT
from cascadelab.core.geo import Zone, resolve_zone
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.clean import (
    ConflateReport,
    HospitalCheckReport,
    conflate,
    deduplicate,
    strip_outlines,
    verify_hospitals,
)
from cascadelab.pipeline.sources import REGISTRY, SourceRequest

log = logging.getLogger(__name__)


def _forget_simulation(folder: Path) -> None:
    """Les sites ou les liens changent : la simulation affichée sur la carte est périmée."""
    (folder / "simulation.json").unlink(missing_ok=True)


def data_dir() -> Path:
    return Path(os.environ.get("CASCADELAB_DATA_DIR", ROOT / "data"))


ACTIVE_ZONE_FILE = "zone_active.txt"


def active_zone(slug: str) -> str:
    """Zone du dernier `cascadelab fetch` de la ville (demo si aucun).

    Les commandes lancées sans `--zone` l'utilisent : après `fetch --zone ville`,
    `liens`, `build`, `simulate` et `map` travaillent sur la ville entière.
    """
    path = data_dir() / "processed" / slug / ACTIVE_ZONE_FILE
    zone = path.read_text(encoding="utf-8").strip() if path.exists() else ""
    return zone or "demo"


@dataclass
class FetchReport:
    city: str
    zone: Zone
    nodes: list[Node]
    output: Path
    counts: Counter[tuple[str, str]] = field(default_factory=Counter)  # dans la zone
    outside: Counter[tuple[str, str]] = field(default_factory=Counter)  # marge de recherche
    warnings: list[str] = field(default_factory=list)
    conflation: ConflateReport = field(default_factory=ConflateReport)
    hospitals: HospitalCheckReport | None = None  # None : vérification non faite


def city_slug(city: dict[str, Any]) -> str:
    return str(city.get("slug") or city["name"]).lower().replace(" ", "-")


def enabled_layers_by_source(city: dict[str, Any]) -> dict[str, list[Layer]]:
    """Couches actives de la ville, groupées par source."""
    out: dict[str, list[Layer]] = {}
    for layer_name, conf in city.get("layers", {}).items():
        if not conf.get("enabled"):
            continue
        for source in conf.get("sources", []):
            out.setdefault(source, []).append(Layer(layer_name))
    return out


def zone_metadata(city: str, zone: Zone, city_name: str | None = None) -> dict[str, Any]:
    """Infos lues par la carte (map/) : ville, nom et forme de la zone."""
    meta: dict[str, Any] = {
        "city": city,
        "city_name": city_name or city,
        "zone": {"slug": zone.slug, "name": zone.name},
    }
    if zone.is_circle:
        meta["zone"].update(center=[zone.lon, zone.lat], radius_m=zone.radius_m)
    elif zone.outline:
        # Contour de la commune (OSM), en GeoJSON : dessiné par la carte
        meta["zone"]["outline"] = {
            "type": "MultiPolygon",
            "coordinates": [[[list(p) for p in ring] for ring in poly] for poly in zone.outline],
        }
    return meta


def to_geojson(nodes: list[Node], metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "metadata": metadata or {},
        "features": [
            {
                "type": "Feature",
                "id": n.id,
                "geometry": {"type": "Point", "coordinates": [n.lon, n.lat]},
                "properties": {
                    "id": n.id,
                    "layer": n.layer.value,
                    "kind": n.kind,
                    "name": n.name,
                    "source": n.source,
                    **{k: v for k, v in n.attrs.items() if k != "name"},
                },
            }
            for n in nodes
        ],
    }


def search_buffers(rules: list[dict[str, Any]], city: dict[str, Any]) -> dict[Layer, float]:
    """Marge de recherche autour de la zone, par couche source des règles actives.

    Pour trouver S(j) = { sources à moins de D_max de j } d'une cible j au bord de la
    zone, il faut connaître les sources jusqu'à D_max au-delà du bord : la marge d'une
    couche est donc le plus grand D_max des règles dont elle est la source.
    """
    active = {name for name, conf in city.get("layers", {}).items() if conf.get("enabled")}
    out: dict[Layer, float] = {}
    for rule in rules:
        if rule.get("enabled", True) is False or rule["target"]["layer"] not in active:
            continue
        layer = Layer(rule["source"]["layer"])
        # Règle sans seuil (`max_distance_m: null`) : elle prend la source la plus
        # proche parmi celles qui sont cherchées pour les autres règles.
        d_max = rule.get("max_distance_m")
        out[layer] = max(out.get(layer, 0.0), 0.0 if d_max is None else float(d_max))
    return out


def road_buffer(rules: list[dict[str, Any]], city: dict[str, Any]) -> float | None:
    """Marge autour de la zone pour les routes, ou None si aucune règle active n'en a besoin.

    Un trajet de moins de D_max partant d'une cible reste à moins de D_max d'elle :
    la marge est le plus grand D_max des règles `distance_route` actives.
    """
    active = {name for name, conf in city.get("layers", {}).items() if conf.get("enabled")}
    found = [
        float(rule.get("max_distance_m") or 0.0)
        for rule in rules
        if rule.get("link_condition") == "distance_route"
        and rule.get("enabled", True) is not False
        and rule["target"]["layer"] in active
    ]
    return max(found) if found else None


def with_boundary(zone: Zone, settings: dict[str, Any], raw_dir: Path, offline: bool) -> Zone:
    """Zone « ville » avec le contour officiel de la commune dans OSM.

    Le contour sert à trier les sites (dans la commune, ou dans la marge de recherche
    autour du bord, marqués `hors_zone`) et à le dessiner sur la carte.
    """
    from cascadelab.pipeline.sources.osm import OsmSource

    osm = OsmSource(settings.get("osm"))
    if not offline:
        osm.fetch_boundary(zone, raw_dir)
    return osm.load_boundary(zone, raw_dir)


def check_hospitals(
    nodes: list[Node], city: dict[str, Any], offline: bool
) -> tuple[tuple[list[Node], HospitalCheckReport] | None, str | None]:
    """Vérifie les hôpitaux OSM avec la liste OFSP (`clean.verify_hospitals` dans la config).

    Si la liste ne peut pas être obtenue, les nœuds restent tels quels et un
    avertissement est renvoyé : le reste du pipeline n'en dépend pas.
    """
    import urllib.error

    from cascadelab.pipeline.sources.adresses import Geocoder
    from cascadelab.pipeline.sources.ofsp import OfspHospitals

    if not city.get("clean", {}).get("verify_hospitals", False):
        return None, None
    if not any(n.kind == "hospital" for n in nodes):
        return None, None
    settings = city.get("sources", {})
    shared = data_dir() / "raw" / "_commun"
    ofsp = OfspHospitals(settings.get("ofsp"))
    try:
        if not offline:
            ofsp.fetch(shared)
        sites = ofsp.load(shared)
    except FileNotFoundError:
        log.warning(
            "OFSP : liste des hôpitaux absente (%s). Lancer `cascadelab fetch` en ligne "
            "pour vérifier les hôpitaux OSM.",
            ofsp.path(shared),
        )
        return None, None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return None, f"Hôpitaux non vérifiés (liste OFSP indisponible : {e})"
    geocoder = Geocoder(shared / "adresses" / "geocodage.json", settings.get("adresses"), offline)
    report = HospitalCheckReport()
    try:
        checked = verify_hospitals(nodes, sites, geocoder, report)
    except (urllib.error.URLError, TimeoutError) as e:
        return None, f"Hôpitaux non vérifiés (géocodage swisstopo indisponible : {e})"
    finally:
        geocoder.save()
    return (checked, report), None


def official_places(city: dict[str, Any], zone: Zone, offline: bool) -> list[dict[str, Any]] | None:
    """Quartiers officiels si la config le demande (`noms: swissnames3d`), sinon None
    (quartiers OSM). En cas d'échec, repli sur OSM avec un avertissement."""
    import urllib.error

    from cascadelab.pipeline.sources import swissnames3d
    from cascadelab.pipeline.sources.quartiers import zone_bbox

    if city.get("noms", "osm") != "swissnames3d":
        return None
    shared = data_dir() / "raw" / "_commun"
    settings = city.get("sources", {}).get("swissnames3d")
    try:
        if not offline:
            swissnames3d.fetch(shared, settings)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        log.warning("swissNAMES3D indisponible (%s) : quartiers OSM utilisés", e)
    places = swissnames3d.load(shared, zone_bbox(zone), settings)
    if places is None:
        log.warning("swissNAMES3D absent : quartiers OSM utilisés. Lancer fetch en ligne.")
    return places


def fetch_city(city: dict[str, Any], zone_name: str = "demo", offline: bool = False) -> FetchReport:
    """Télécharge (sauf `offline`), lit, nettoie et écrit les nœuds d'une ville."""
    zone = resolve_zone(city, zone_name)
    slug = city_slug(city)
    settings = city.get("sources", {})
    if not zone.is_circle:
        zone = with_boundary(zone, settings, data_dir() / "raw" / slug / zone.slug / "osm", offline)
    from cascadelab.core.config import load_dependency_rules

    rules = load_dependency_rules()
    buffers = search_buffers(rules, city)
    roads_buffer = road_buffer(rules, city)
    if roads_buffer is not None and not offline:
        from cascadelab.pipeline.sources.routes import fetch_roads

        roads_dir = data_dir() / "raw" / slug / zone.slug / "routes"
        fetch_roads(zone.expanded(roads_buffer), roads_dir, settings.get("osm"))
    nodes: list[Node] = []
    for source_name, layers in enabled_layers_by_source(city).items():
        if source_name not in REGISTRY:
            raise ValueError(f"Source inconnue : {source_name!r}")
        source = REGISTRY[source_name](settings.get(source_name))  # type: ignore[call-arg]
        req = SourceRequest(
            city=city,
            zone=zone,
            layers=tuple(layers),
            raw_dir=data_dir() / "raw" / slug / zone.slug / source_name,
            buffers=buffers,
            shared_dir=data_dir() / "raw" / "_commun",
        )
        if not offline:
            source.fetch(req)
        nodes.extend(source.parse(req))

    conflation = ConflateReport()
    nodes = conflate(nodes, conflation)
    dedup_m = float(city.get("clean", {}).get("dedup_distance_m", 100))
    nodes = deduplicate(nodes, dedup_m)
    hospitals, warning = check_hospitals(nodes, city, offline)
    if hospitals is not None:
        nodes = hospitals[0]
    nodes = strip_outlines(nodes)
    # Nom affiché et code de chaque site, d'après son quartier OSM
    # (pipeline/sources/quartiers.py). Lieux de la zone et de la marge des postes.
    from cascadelab.pipeline.sources.quartiers import fetch_places, name_by_quarter

    places_dir = data_dir() / "raw" / slug / zone.slug / "quartiers"
    places_zone = zone.expanded(buffers.get(Layer.ENERGIE, 0.0))
    if not offline:
        fetch_places(places_zone, places_dir, settings.get("osm"))
    nodes = name_by_quarter(nodes, places_dir, official_places(city, places_zone, offline))

    out = data_dir() / "processed" / slug / zone.slug / "nodes.geojson"
    out.parent.mkdir(parents=True, exist_ok=True)
    (out.parent.parent / ACTIVE_ZONE_FILE).write_text(zone.slug, encoding="utf-8")
    _forget_simulation(out.parent)
    geojson = to_geojson(nodes, zone_metadata(slug, zone, city.get("name")))
    out.write_text(json.dumps(geojson, ensure_ascii=False, indent=1), encoding="utf-8")

    report = FetchReport(city=slug, zone=zone, nodes=nodes, output=out, conflation=conflation)
    report.hospitals = hospitals[1] if hospitals is not None else None
    if warning:
        report.warnings.append(warning)
    report.counts = Counter((n.layer.value, n.kind) for n in nodes if not n.attrs.get("hors_zone"))
    report.outside = Counter((n.layer.value, n.kind) for n in nodes if n.attrs.get("hors_zone"))
    for required in city.get("clean", {}).get("required_kinds", []):
        if not any(kind == required for _, kind in report.counts + report.outside):
            report.warnings.append(
                f"Aucun site de type {required!r} dans la zone : agrandir le rayon ?"
            )
    return report


def read_nodes(path: Path) -> tuple[list[Node], Zone | None, dict[str, Any]]:
    """Relit un `nodes.geojson` écrit par `fetch_city` : nœuds, zone et métadonnées."""
    geojson = json.loads(path.read_text(encoding="utf-8"))
    nodes = []
    for f in geojson["features"]:
        p = dict(f["properties"])
        lon, lat = f["geometry"]["coordinates"][:2]
        nid, layer, kind = p.pop("id"), p.pop("layer"), p.pop("kind")
        name, source = p.pop("name", None), p.pop("source", None)
        nodes.append(Node(nid, Layer(layer), kind, lon, lat, name, source, p))
    meta = geojson.get("metadata") or {}
    z = meta.get("zone") or {}
    zone = None
    if "center" in z and "radius_m" in z:
        zone = Zone(
            name=z.get("name", "demo"),
            lon=float(z["center"][0]),
            lat=float(z["center"][1]),
            radius_m=float(z["radius_m"]),
        )
    elif z.get("outline"):
        polygons = [
            [[(float(p[0]), float(p[1])) for p in ring] for ring in poly]
            for poly in z["outline"]["coordinates"]
        ]
        zone = Zone(name=z.get("name", "ville"), outline=tuple(polygons))
    return nodes, zone, meta


@dataclass
class LinkReport:
    city: str
    zone: str
    links: list[Any]  # EstimatedLink
    rules: list[Any]  # RuleReport
    output: Path


def links_to_geojson(
    links: list[Any], nodes: list[Node], metadata: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Liens en LineString (source → cible), propriétés = champs de `Dependency`."""
    pos = {n.id: [n.lon, n.lat] for n in nodes}
    features = []
    for link in links:
        dep = link.dependency
        features.append(
            {
                "type": "Feature",
                "id": f"{dep.rule}:{dep.source}->{dep.target}",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [pos[dep.source], pos[dep.target]],
                },
                "properties": {
                    "source": dep.source,
                    "target": dep.target,
                    "type": dep.type.value,
                    "effect": dep.effect.value,
                    "probability": dep.probability,
                    "delay_min": dep.delay_min,
                    "states": [s.value for s in dep.states],
                    "rule": dep.rule,
                    "estimated": dep.estimated,
                    "confidence": dep.confidence,
                    "group": dep.group,
                    "min_sources": dep.min_sources,
                    # explications, pas lues par le moteur
                    "origin": "estime" if dep.estimated else "donnee",
                    "distance_m": link.distance_m,
                    "rank": link.rank,
                    "method": link.method,
                    "reference": link.reference,
                    "repli": link.repli,
                },
            }
        )
    return {"type": "FeatureCollection", "metadata": metadata or {}, "features": features}


def link_city(city: dict[str, Any], zone_name: str = "demo") -> LinkReport:
    """Estime les liens entre les sites déjà récupérés (`cascadelab fetch`)."""
    from cascadelab.core.config import load_dependency_rules
    from cascadelab.pipeline.dependencies import estimate_dependencies

    slug, zone_slug = city_slug(city), resolve_zone(city, zone_name).slug
    folder = data_dir() / "processed" / slug / zone_slug
    from cascadelab.pipeline.sources.routes import load_roads

    nodes, _, meta = read_nodes(folder / "nodes.geojson")
    roads = load_roads(data_dir() / "raw" / slug / zone_slug / "routes")
    links, reports = estimate_dependencies(nodes, load_dependency_rules(), roads)
    out = folder / "dependencies.geojson"
    _forget_simulation(folder)
    geojson = links_to_geojson(links, nodes, meta)
    out.write_text(json.dumps(geojson, ensure_ascii=False, indent=1), encoding="utf-8")
    return LinkReport(slug, zone_slug, links, reports, out)
