"""Contrat commun des sources de données.

Chaque source (OSM, map.geo.admin.ch, GTFS, OFS, swisstopo…) est un plugin :
une classe qui suit `Source` et s'enregistre avec `@register`. Les couches à
utiliser pour une ville sont choisies dans `cities/<ville>.yaml`, donc ajouter
une couche ou une source ne demande aucun changement ailleurs.

Sources prévues (étapes 1 et 2 du plan) :
- `osm`        électricité, eau, santé et secours (OpenStreetMap)
- `geoadmin`   antennes (map.geo.admin.ch)
- `gtfs`       métro m1/m2, bus (horaires GTFS suisses)
- `ofs`        population par hectare (OFS)
- `swisstopo`  bâtiments 3D (swissBUILDINGS3D)
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Protocol

from cascadelab.core.model import Layer, Node


class Source(Protocol):
    name: str
    layers: tuple[Layer, ...]

    def fetch(self, city: dict[str, Any], raw_dir: Path) -> None:
        """Télécharge les données brutes de la ville dans `raw_dir`."""
        ...

    def parse(self, city: dict[str, Any], raw_dir: Path) -> Iterable[Node]:
        """Transforme les données brutes en nœuds du modèle commun."""
        ...


REGISTRY: dict[str, type[Source]] = {}


def register(name: str) -> Callable[[type[Source]], type[Source]]:
    """Décorateur : `@register("osm")` rend la source utilisable par la config."""

    def wrap(cls: type[Source]) -> type[Source]:
        REGISTRY[name] = cls
        return cls

    return wrap
