"""Outils géographiques simples (sans dépendance lourde)."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from cascadelab.core.gpkg import Polygon, point_in_polygon

EARTH_RADIUS_M = 6_371_000.0


def distance_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Distance à vol d'oiseau en mètres (formule de haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def lv95_to_wgs84(e: float, n: float) -> tuple[float, float]:
    """(lon, lat) WGS84 d'un point en coordonnées suisses MN95 / LV95 (EPSG:2056).

    Formules approchées de swisstopo, « Formules approchées pour la transformation
    entre des coordonnées de projection suisses et WGS84 » (déc. 2016), § 4.1.
    Précision annoncée : mieux que 0,12" en longitude et 0,08" en latitude
    (quelques mètres), suffisant pour placer un poste sur une carte, pas pour la
    mensuration. https://www.swisstopo.admin.ch/dam/fr/sd-web/KLRCX9XIdXDu/ch1903wgs84-FR.pdf
    """
    y = (e - 2_600_000) / 1_000_000
    x = (n - 1_200_000) / 1_000_000
    lam = 2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x**2 - 0.0436 * y**3
    phi = (
        16.9023892
        + 3.238272 * x
        - 0.270978 * y**2
        - 0.002528 * x**2
        - 0.0447 * y**2 * x
        - 0.0140 * x**3
    )
    return lam * 100 / 36, phi * 100 / 36


def distance_to_segment_m(
    lon: float, lat: float, a: tuple[float, float], b: tuple[float, float]
) -> float:
    """Distance en mètres d'un point au segment [a, b] (lon/lat), au mètre près.

    Les trois points sont projetés dans une projection équirectangulaire centrée sur
    le point (Snyder 1987, « Map Projections: A Working Manual », USGS Professional
    Paper 1395, p. 90 : x = R·λ·cos φ0, y = R·φ), puis on prend la distance
    euclidienne au segment (projection orthogonale bornée aux extrémités). Sur
    quelques kilomètres, l'écart avec la distance sur la sphère est négligeable.
    """
    k = math.radians(1) * EARTH_RADIUS_M
    cos0 = math.cos(math.radians(lat))
    ax, ay = (a[0] - lon) * k * cos0, (a[1] - lat) * k
    bx, by = (b[0] - lon) * k * cos0, (b[1] - lat) * k
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length2))
    return math.hypot(ax + t * dx, ay + t * dy)


@dataclass(frozen=True)
class Zone:
    """Zone géographique à traiter : un cercle (quartier de démo) ou une zone OSM (ville).

    Une zone OSM reçoit son contour officiel (`outline`, relation `boundary=administrative`
    d'OSM, lue par la source `osm`) : un site est dans la zone s'il est dans ce contour
    (test du point dans le polygone, Shimrat 1962). `buffer_m` élargit la zone de
    recherche autour du contour, comme le rayon agrandi du cercle.
    """

    name: str
    # cercle
    lat: float | None = None
    lon: float | None = None
    radius_m: float | None = None
    # zone administrative OSM
    osm_name: str | None = None
    admin_level: int | None = None
    # pays (code ISO 3166-1, ex. CH) : lève l'ambiguïté entre communes homonymes
    # (Montreux VD et Montreux en France, toutes deux au niveau 8)
    country: str | None = None
    outline: tuple[Polygon, ...] = ()  # polygones (lon, lat) de la commune
    buffer_m: float = 0.0  # marge de recherche autour du contour

    @property
    def is_circle(self) -> bool:
        return self.radius_m is not None

    def contains(self, lon: float, lat: float) -> bool:
        if self.is_circle:
            assert self.lat is not None and self.lon is not None and self.radius_m is not None
            return distance_m(self.lon, self.lat, lon, lat) <= self.radius_m
        if not self.outline:
            return True  # contour inconnu : le filtrage est fait par la source (zone OSM)
        if any(point_in_polygon(lon, lat, poly) for poly in self.outline):
            return True
        return self.buffer_m > 0 and self.distance_to_edge_m(lon, lat) <= self.buffer_m

    def distance_to_edge_m(self, lon: float, lat: float) -> float:
        """Distance du point au bord le plus proche du contour (m)."""
        best = math.inf
        # écarte vite les segments entièrement plus loin que la marge (en degrés)
        dlat = (self.buffer_m + 1000) / (math.radians(1) * EARTH_RADIUS_M)
        dlon = dlat / math.cos(math.radians(lat))
        for poly in self.outline:
            for ring in poly:
                for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                    if (
                        min(a[1], b[1]) > lat + dlat
                        or max(a[1], b[1]) < lat - dlat
                        or min(a[0], b[0]) > lon + dlon
                        or max(a[0], b[0]) < lon - dlon
                    ):
                        continue
                    best = min(best, distance_to_segment_m(lon, lat, a, b))
        return best

    def bbox(self) -> tuple[float, float, float, float] | None:
        """(ouest, sud, est, nord) du contour, élargi de `buffer_m` ; None sans contour."""
        if not self.outline:
            return None
        pts = [p for poly in self.outline for ring in poly for p in ring]
        lons, lats = [p[0] for p in pts], [p[1] for p in pts]
        mid = math.radians((min(lats) + max(lats)) / 2)
        dlat = self.buffer_m / (math.radians(1) * EARTH_RADIUS_M)
        dlon = dlat / math.cos(mid)
        return min(lons) - dlon, min(lats) - dlat, max(lons) + dlon, max(lats) + dlat

    def expanded(self, buffer_m: float) -> Zone:
        """La même zone, agrandie de `buffer_m` (rayon du cercle ou marge autour du contour)."""
        if buffer_m <= 0:
            return self
        if self.is_circle:
            assert self.radius_m is not None
            return Zone(self.name, self.lat, self.lon, self.radius_m + buffer_m)
        return replace(self, buffer_m=self.buffer_m + buffer_m)

    def with_outline(self, outline: list[Polygon]) -> Zone:
        return replace(self, outline=tuple(outline))

    @property
    def slug(self) -> str:
        return "demo" if self.is_circle else "ville"


def resolve_zone(city: dict[str, Any], zone: str = "demo") -> Zone:
    """Zone d'une ville : `demo` (quartier de démo) ou `ville` (zone OSM entière)."""
    if zone == "demo":
        demo = city.get("demo_area")
        if not demo:
            raise ValueError(f"Pas de quartier de démo défini pour {city.get('name')!r}.")
        c = demo["center"]
        return Zone(
            name=demo.get("name", "demo"),
            lat=float(c["lat"]),
            lon=float(c["lon"]),
            radius_m=float(demo["radius_m"]),
        )
    if zone == "ville":
        area = city["osm_area"]
        return Zone(
            name=city.get("name", area["name"]),
            osm_name=area["name"],
            admin_level=int(area["admin_level"]),
            country=area.get("country", city.get("country")),
        )
    raise ValueError(f"Zone inconnue : {zone!r} (attendu : demo ou ville)")
