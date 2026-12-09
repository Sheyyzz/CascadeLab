"""Dédoublonnage des sites.

Dans OSM, un même site est souvent dessiné plusieurs fois : un point et un
contour, ou plusieurs bâtiments d'un même hôpital avec le même nom. Deux nœuds
sont considérés comme le même site s'ils viennent de la même source, ont le
même type, sont à moins de `max_distance_m`, et ont le même nom (ou si l'un des
deux n'a pas de nom).

On garde la version la plus complète (relation > contour > point, puis le plus
d'attributs) et on note les identifiants fusionnés dans `attrs["merged_ids"]`.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import replace

from cascadelab.core.geo import distance_m
from cascadelab.core.model import Node

_OSM_RANK = {"relation": 0, "way": 1, "node": 2}


def _norm(name: str | None) -> str:
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return " ".join(s.casefold().split())


def _priority(node: Node) -> tuple[int, int]:
    return (_OSM_RANK.get(str(node.attrs.get("osm_type")), 3), -len(node.attrs))


def _same_site(a: Node, b: Node, max_distance_m: float) -> bool:
    # Deux sources différentes (ex. OFEN et OSM) sont rapprochées par `conflate.py`,
    # pas ici : un poste OFEN sans nom serait sinon absorbé par un poste OSM voisin.
    if a.kind != b.kind or a.source != b.source:
        return False
    na, nb = _norm(a.name), _norm(b.name)
    if na and nb and na != nb:
        return False
    return distance_m(a.lon, a.lat, b.lon, b.lat) <= max_distance_m


def deduplicate(nodes: Iterable[Node], max_distance_m: float = 100.0) -> list[Node]:
    kept: list[Node] = []
    merged: dict[str, list[str]] = {}
    for node in sorted(nodes, key=_priority):
        for k in kept:
            if _same_site(k, node, max_distance_m):
                merged.setdefault(k.id, []).append(node.id)
                break
        else:
            kept.append(node)
    return [
        replace(n, attrs={**n.attrs, "merged_ids": merged[n.id]}) if n.id in merged else n
        for n in kept
    ]
