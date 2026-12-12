"""Rapprochement des postes OFEN et OSM (même poste décrit par deux sources).

Les noms diffèrent d'une source à l'autre (« UW … » dans le jeu OFEN, « Poste de … »
dans OSM) : le dédoublonnage par nom (`dedup.py`) ne les reconnaît pas. On utilise
donc la géométrie, avec le test du point dans le polygone (Shimrat 1962, voir
`core/gpkg.py`), dans les deux sens :

1. le nœud OSM tombe **dans le contour officiel** du poste OFEN (`station_surface`) ;
2. le point officiel du poste OFEN (`station_point`) tombe **dans le contour OSM** du
   poste (surface `power=substation`). Le contour officiel manque souvent, le contour
   OSM beaucoup moins.

Le nœud OFEN est gardé (source officielle, origine « donnée ») ; l'identifiant et le
nom OSM sont notés dans `merged_ids` et `osm_name`.

Un poste OSM qui ne correspond à aucun poste OFEN peut quand même être relié au jeu
de l'OFEN par ses lignes : si **l'extrémité d'une ligne > 36 kV** (`ligne_electrique`)
tombe dans son contour, le poste est raccordé à cette ligne, donc > 36 kV. C'est la
règle des modèles de réseau construits depuis OSM : « Line endpoints that fall within
a substation footprint are assigned to that substation » (Britto et al. 2026,
*Building Power Grid Models from Open Data*, arXiv:2605.04289, § 3.3.9). La tension
de la ligne (valeur OFEN) est gardée dans `tension_ofen`.

Aucun seuil de distance n'est ajouté : Britto et al. élargissent les contours de
≈ 66 m, on garde le contour tel quel. Sans contour d'aucun côté, les deux nœuds sont
gardés, et le rapport du pipeline compte ces cas (limite documentée dans
docs/sources.md).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from cascadelab.core.gpkg import point_in_polygon
from cascadelab.core.model import Node
from cascadelab.pipeline.sources.ofen import LINE_END_KIND
from cascadelab.pipeline.sources.osm import OUTLINE_KEY, TENSION_HT

SURFACE_KEY = "_surface"


@dataclass
class ConflateReport:
    merged: int = 0  # nœuds OSM fusionnés dans un poste OFEN
    without_surface: int = 0  # postes OFEN sans contour publié
    by_osm_outline: int = 0  # dont : point OFEN dans le contour OSM
    by_line_end: int = 0  # postes OSM > 36 kV par une extrémité de ligne OFEN


def _inside(lon: float, lat: float, surfaces: list) -> bool:
    return any(point_in_polygon(lon, lat, poly) for poly in surfaces)


def conflate(nodes: Iterable[Node], report: ConflateReport | None = None) -> list[Node]:
    nodes = list(nodes)
    report = report if report is not None else ConflateReport()
    line_ends = [n for n in nodes if n.kind == LINE_END_KIND]
    nodes = [n for n in nodes if n.kind != LINE_END_KIND]
    official = [n for n in nodes if SURFACE_KEY in n.attrs or n.attrs.get("origine") == "donnee"]
    report.without_surface = sum(1 for n in official if SURFACE_KEY not in n.attrs)
    official_ids = {n.id for n in official}
    absorbed: dict[str, list[Node]] = {}
    for n in nodes:
        if n.id in official_ids:
            continue
        outline = n.attrs.get(OUTLINE_KEY)
        for o in official:
            if o.kind != n.kind:
                continue
            if SURFACE_KEY in o.attrs and _inside(n.lon, n.lat, o.attrs[SURFACE_KEY]):
                absorbed.setdefault(o.id, []).append(n)
                break
            if outline and _inside(o.lon, o.lat, outline):
                absorbed.setdefault(o.id, []).append(n)
                report.by_osm_outline += 1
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
        elif n.kind == "substation" and n.id not in official_ids and attrs.get(OUTLINE_KEY):
            ends = [e for e in line_ends if _inside(e.lon, e.lat, attrs[OUTLINE_KEY])]
            if ends:
                report.by_line_end += 1
                attrs["tension"] = TENSION_HT
                attrs["tension_origine"] = "ligne_ofen"
                volts = sorted(
                    {str(e.attrs["voltage"]) for e in ends if e.attrs.get("voltage")},
                    key=float,
                    reverse=True,
                )
                if volts:
                    attrs["tension_ofen"] = ";".join(volts)
        out.append(replace(n, attrs=attrs))
    return out
