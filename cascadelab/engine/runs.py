"""Résultats rejouables.

Chaque simulation enregistre son scénario, la version des données et la graine
aléatoire dans `data/runs/<run_id>/`. On peut ainsi comparer deux runs, refaire
une démo à l'identique, et les runs servent directement de jeu d'entraînement
au GNN.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    scenario: str
    city: str
    data_version: str  # empreinte des données d'entrée (hash du graphe exporté)
    seed: int
    model: str  # "monte_carlo" ou "gnn"
    code_version: str  # commit git
