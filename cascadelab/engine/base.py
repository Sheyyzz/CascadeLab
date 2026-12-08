"""Interface commune des modèles de cascade.

Le Monte-Carlo vectorisé (étape 2) et le GNN (étape 3) exposent la même
méthode : un scénario en entrée, un `Impact` en sortie. La carte, le LLM de
briefing et le bridge du cyber range appellent l'un ou l'autre sans changement,
et la comparaison vitesse / précision de l'étape 3 se fait sur les mêmes champs.
"""

from __future__ import annotations

from typing import Protocol

from cascadelab.core.model import Impact, Scenario


class CascadeModel(Protocol):
    name: str

    def simulate(self, scenario: Scenario) -> Impact: ...
