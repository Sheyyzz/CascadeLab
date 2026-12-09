"""Contrat commun des sources de données.

Chaque source (OSM, map.geo.admin.ch, GTFS, OFS, swisstopo…) est un plugin :
une classe qui suit `Source` et s'enregistre avec `@register`. Les couches à
utiliser pour une ville sont choisies dans `cities/<ville>.yaml`, donc ajouter
une couche ou une source ne demande aucun changement ailleurs.

Sources prévues (étapes 1 et 2 du plan) :
- `osm`        électricité, eau, santé et secours (OpenStreetMap)   → osm.py
- `ofen`       postes électriques > 36 kV (OFEN, jeu national)    → ofen.py
- `ofcom`      stations de téléphonie mobile (OFCOM, jeu national) → ofcom.py

Réseau routier (pas un plugin : il ne crée pas de sites, il sert à la distance par
la route des règles `distance_route`)                              → routes.py

Listes de référence (pas des plugins : elles vérifient les sites, sans en créer) :
- liste officielle des hôpitaux (OFSP)                            → ofsp.py
- géocodage des adresses (swisstopo, geo.admin.ch)                → adresses.py
- `gtfs`       arrêts de métro, tram et bus (horaire GTFS suisse) → gtfs.py
- `ofs`        population par hectare (OFS)
- `swisstopo`  bâtiments 3D (swissBUILDINGS3D)
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from cascadelab.core.geo import Zone
from cascadelab.core.model import Layer, Node


@dataclass(frozen=True)
class SourceRequest:
    """Ce qu'on demande à une source : quelle ville, quelle zone, quelles couches."""

    city: dict[str, Any]
    zone: Zone
    layers: tuple[Layer, ...]
    raw_dir: Path  # dossier des données brutes de cette source, pour cette ville et zone
    # Dossier des jeux nationaux, communs à toutes les villes (ex. couche OFEN > 36 kV) :
    # téléchargés une fois, puis découpés autour de chaque zone.
    shared_dir: Path | None = None
    # Marge de recherche par couche autour de la zone (m). Les sites qui en alimentent
    # d'autres (ex. postes électriques) sont cherchés plus loin que la zone, sinon un
    # site près du bord serait relié au mauvais poste. Ils sont marqués `hors_zone`.
    buffers: dict[Layer, float] = field(default_factory=dict)

    def zone_for(self, layer: Layer) -> Zone:
        return self.zone.expanded(self.buffers.get(layer, 0.0))


class Source(Protocol):
    name: str

    def fetch(self, req: SourceRequest) -> None:
        """Télécharge les données brutes dans `req.raw_dir`."""
        ...

    def parse(self, req: SourceRequest) -> Iterable[Node]:
        """Transforme les données brutes en nœuds du modèle commun."""
        ...


REGISTRY: dict[str, type[Source]] = {}


def register(name: str) -> Callable[[type[Source]], type[Source]]:
    """Décorateur : `@register("osm")` rend la source utilisable par la config."""

    def wrap(cls: type[Source]) -> type[Source]:
        REGISTRY[name] = cls
        return cls

    return wrap
