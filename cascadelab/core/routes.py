"""Réseau routier et distance par la route.

Mühlhofer et al. (2023), RESS 234:109194 :

- Table 1, « Distance Threshold » : avec accès routier, « the shortest path via road
  edges connecting source and target nodes must not exceed the specified threshold » ;
- Table B.1 : réseau routier simplifié en carrefours (nœuds) et rues (arêtes) ;
- annexe C.1.3 : « Road paths […] were computed based on a Dijkstra's shortest path
  algorithm » (Dijkstra 1959).

Deux choix que le papier ne précise pas (voir docs/liens-automatiques.md) :

- un site est rattaché au nœud routier le plus proche (même méthode que
  `osmnx.distance.nearest_nodes`, Boeing 2017) ; le trajet est mesuré entre ces nœuds ;
- les routes sont parcourues dans les deux sens (sens uniques ignorés).
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Iterable
from dataclasses import dataclass, field

import numpy as np

from cascadelab.core.geo import EARTH_RADIUS_M, distance_m


@dataclass
class RoadGraph:
    """Graphe non orienté : nœuds OSM (lon, lat), arêtes pondérées par leur longueur (m)."""

    coords: dict[int, tuple[float, float]] = field(default_factory=dict)
    adj: dict[int, list[tuple[int, float]]] = field(default_factory=dict)

    @classmethod
    def from_ways(cls, ways: Iterable[tuple[list[int], list[tuple[float, float]]]]) -> RoadGraph:
        """Graphe depuis des chemins OSM : (ids des nœuds, coordonnées lon/lat des nœuds)."""
        g = cls()
        for ids, pts in ways:
            for i, p in zip(ids, pts, strict=True):
                g.coords[i] = p
                g.adj.setdefault(i, [])
            for k in range(len(ids) - 1):
                (a, pa), (b, pb) = (ids[k], pts[k]), (ids[k + 1], pts[k + 1])
                length = distance_m(pa[0], pa[1], pb[0], pb[1])
                g.adj[a].append((b, length))
                g.adj[b].append((a, length))
        return g

    def __len__(self) -> int:
        return len(self.coords)

    def nearest(self, points: list[tuple[float, float]]) -> list[tuple[int, float]]:
        """Pour chaque point (lon, lat) : le nœud routier le plus proche et sa distance (m)."""
        if not self.coords or not points:
            return []
        ids = np.array(list(self.coords))
        lon, lat = np.radians(np.array(list(self.coords.values()))).T
        out = []
        for plon, plat in points:
            # haversine, comme cascadelab.core.geo.distance_m
            p1, p2 = math.radians(plat), lat
            a = (
                np.sin((p2 - p1) / 2) ** 2
                + math.cos(p1) * np.cos(p2) * np.sin((lon - math.radians(plon)) / 2) ** 2
            )
            d = 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(a))
            i = int(np.argmin(d))
            out.append((int(ids[i]), float(d[i])))
        return out

    def lengths_from(self, start: int, cutoff: float = math.inf) -> dict[int, float]:
        """Dijkstra (1959) : longueur du plus court chemin de `start` à chaque nœud ≤ cutoff."""
        dist = {start: 0.0}
        heap = [(0.0, start)]
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist[u]:
                continue
            for v, w in self.adj.get(u, ()):
                nd = d + w
                if nd <= cutoff and nd < dist.get(v, math.inf):
                    dist[v] = nd
                    heapq.heappush(heap, (nd, v))
        return dist
