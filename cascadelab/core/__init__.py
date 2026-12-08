"""Modèle de données commun à tous les composants.

Le pipeline, le graphe, le moteur, les IA et le bridge du cyber range utilisent
tous ces types. Aucun autre module ne redéfinit ce qu'est un nœud ou une dépendance.
"""

from cascadelab.core.model import (
    Dependency,
    DependencyType,
    Failure,
    Impact,
    Layer,
    Node,
    Scenario,
)

__all__ = [
    "Dependency",
    "DependencyType",
    "Failure",
    "Impact",
    "Layer",
    "Node",
    "Scenario",
]
