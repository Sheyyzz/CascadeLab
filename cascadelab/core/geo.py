"""Outils géographiques simples (sans dépendance lourde)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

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


@dataclass(frozen=True)
class Zone:
    """Zone géographique à traiter : un cercle (quartier de démo) ou une zone OSM (ville)."""

    name: str
    # cercle
    lat: float | None = None
    lon: float | None = None
    radius_m: float | None = None
    # zone administrative OSM
    osm_name: str | None = None
    admin_level: int | None = None

    @property
    def is_circle(self) -> bool:
        return self.radius_m is not None

    def contains(self, lon: float, lat: float) -> bool:
        if not self.is_circle:
            return True  # le filtrage est fait par la source (zone OSM)
        assert self.lat is not None and self.lon is not None and self.radius_m is not None
        return distance_m(self.lon, self.lat, lon, lat) <= self.radius_m

    def expanded(self, buffer_m: float) -> Zone:
        """Le même cercle, agrandi de `buffer_m` (une zone OSM reste inchangée)."""
        if not self.is_circle or buffer_m <= 0:
            return self
        assert self.radius_m is not None
        return Zone(self.name, self.lat, self.lon, self.radius_m + buffer_m)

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
        )
    raise ValueError(f"Zone inconnue : {zone!r} (attendu : demo ou ville)")
