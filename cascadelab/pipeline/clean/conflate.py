"""Rapprochement des postes OFEN et OSM (même poste décrit par deux sources).

Les noms diffèrent d'une source à l'autre (« UW … » dans le jeu OFEN, « Poste de … »
dans OSM) : le dédoublonnage par nom (`dedup.py`) ne les reconnaît pas. On utilise
donc la géométrie publiée par l'OFEN : un nœud OSM du même type dont la position
tombe **dans le contour officiel du poste** (table `station_surface`) est le même
site. Test du point dans le polygone : Shimrat (1962), voir `core/gpkg.py`.

Aucun seuil de distance n'est ajouté : sans contour publié, les deux nœuds sont
gardés, et le rapport du pipeline compte ces cas (limite documentée dans
docs/sources.md).

Le nœud OFEN est gardé (source officielle, origine « donnée ») ; l'identifiant et le
nom OSM sont notés dans `merged_ids` et `osm_name`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from cascadelab.core.gpkg import point_in_polygon
from cascadelab.core.model import Node

SURFACE_KEY = "_surface"


@dataclass
class ConflateReport:
    merged: int = 0  # nœuds OSM fusionnés dans un poste OFEN
    without_surface: int = 0  # postes OFEN sans contour publié (rapprochement impossible)


def _inside(node: Node, surfaces: list) -> bool:
    return any(point_in_polygon(node.lon, node.lat, poly) for poly in surfaces)


def conflate(nodes: Iterable[Node], report: ConflateReport | None = None) -> list[Node]:
    nodes = list(nodes)
    report = report if report is not None else ConflateReport()
    official = [n for n in nodes if SURFACE_KEY in n.attrs or n.attrs.get("origine") == "donnee"]
    report.without_surface = sum(1 for n in official if SURFACE_KEY not in n.attrs)
    absorbed: dict[str, list[Node]] = {}
    official_ids = {n.id for n in official}
    for n in nodes:
        if n.id in official_ids:
            continue
        for o in official:
            if o.kind == n.kind and SURFACE_KEY in o.attrs and _inside(n, o.attrs[SURFACE_KEY]):
                absorbed.setdefault(o.id, []).append(n)
                break
    gone = {m.id for ms in absorbed.values() for m in ms}
    report.merged = len(gone)
    out = []
    for n in nodes:
        if n.id in gone:
            continue
        attrs = {k: v for k, v in n.attrs.items() if k != SURFACE_KEY}
        if n.id in absorbed:
            ms = absorbed[n.id]
            attrs["merged_ids"] = [*attrs.get("merged_ids", []), *(m.id for m in ms)]
            names = [m.name for m in ms if m.name]
            if names:
                attrs["osm_name"] = names[0]
            # tension exacte : le jeu OFEN ne dit que « > 36 kV », OSM donne parfois la valeur
            volts = [m.attrs["voltage"] for m in ms if m.attrs.get("voltage")]
            if volts and "voltage" not in attrs:
                attrs["voltage"] = volts[0]
        out.append(replace(n, attrs=attrs))
    return out
