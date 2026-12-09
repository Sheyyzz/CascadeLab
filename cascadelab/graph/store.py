"""Stockage du graphe derrière une interface unique.

Deux implémentations prévues (étape 1) :
- `file`  : export Parquet (nœuds + arêtes), voir `files.ParquetStore`. Sans base
            de données : tests, CI, moteur Monte-Carlo et entraînement du GNN.
- `neo4j` : pour l'exploration (Cypher) et la démo.

Le choix se fait avec `CASCADELAB_GRAPH_STORE` (voir `.env.example`).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from cascadelab.core.model import Dependency, Node


class GraphStore(Protocol):
    def write(self, nodes: Iterable[Node], deps: Iterable[Dependency]) -> None: ...

    def nodes(self) -> list[Node]: ...

    def dependencies(self) -> list[Dependency]: ...
