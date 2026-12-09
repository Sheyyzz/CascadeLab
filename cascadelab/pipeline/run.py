"""Enchaînement du pipeline pour une ville : sources → nettoyage → fichiers.

    cascadelab fetch --city lausanne --zone demo

Sorties (hors git, voir data/README.md) :
- `data/raw/<ville>/<zone>/<source>/`        réponses brutes des sources
- `data/processed/<ville>/<zone>/nodes.geojson`  nœuds nettoyés, lisibles dans
  n'importe quel outil SIG (QGIS, geojson.io…)
"""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cascadelab.core.config import ROOT
from cascadelab.core.geo import Zone, resolve_zone
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.clean import deduplicate
from cascadelab.pipeline.sources import REGISTRY, SourceRequest


def data_dir() -> Path:
    return Path(os.environ.get("CASCADELAB_DATA_DIR", ROOT / "data"))


@dataclass
class FetchReport:
    city: str
    zone: Zone
    nodes: list[Node]
    output: Path
    counts: Counter[tuple[str, str]] = field(default_factory=Counter)
    warnings: list[str] = field(default_factory=list)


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


def fetch_city(city: dict[str, Any], zone_name: str = "demo", offline: bool = False) -> FetchReport:
    """Télécharge (sauf `offline`), lit, nettoie et écrit les nœuds d'une ville."""
    zone = resolve_zone(city, zone_name)
    slug = city_slug(city)
    settings = city.get("sources", {})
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
        )
        if not offline:
            source.fetch(req)
        nodes.extend(source.parse(req))

    dedup_m = float(city.get("clean", {}).get("dedup_distance_m", 100))
    nodes = deduplicate(nodes, dedup_m)

    out = data_dir() / "processed" / slug / zone.slug / "nodes.geojson"
    out.parent.mkdir(parents=True, exist_ok=True)
    geojson = to_geojson(nodes, zone_metadata(slug, zone, city.get("name")))
    out.write_text(json.dumps(geojson, ensure_ascii=False, indent=1), encoding="utf-8")

    report = FetchReport(city=slug, zone=zone, nodes=nodes, output=out)
    report.counts = Counter((n.layer.value, n.kind) for n in nodes)
    for required in city.get("clean", {}).get("required_kinds", []):
        if not any(kind == required for _, kind in report.counts):
            report.warnings.append(
                f"Aucun site de type {required!r} dans la zone : agrandir le rayon ?"
            )
    return report
