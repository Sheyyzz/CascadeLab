"""Le GNN entraîné, utilisé comme le Monte-Carlo (`engine.base.CascadeModel`).

Le GNN est un classifieur, comme dans PowerGraph (Varbella et al. 2024) : un site
est compté en panne si la sortie σ du réseau atteint 0,5. Sa probabilité est
alors cette sortie ; sous le seuil, elle vaut 0 (site compté en marche).

Ce que le GNN ne fait pas (le Monte-Carlo le fait) : événements locaux, instants
de panne et remise en service, intervalles de confiance, chemins de risque. Il
répond à une seule question : quels sites tombent avant l'horizon ?
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path

from cascadelab.ai.gnn.entrainement import preparer
from cascadelab.ai.gnn.reseau import Reseau
from cascadelab.core.model import Dependency, FailureMode, Impact, Node, Scenario

SEUIL = 0.5
FICHIER = "modele"


def chemin_modele(dossier_zone: Path) -> Path:
    """data/processed/<ville>/<zone>/gnn/modele.{npz,json}"""
    return dossier_zone / "gnn" / FICHIER


class GnnModel:
    name = "gnn"

    def __init__(
        self,
        nodes: Sequence[Node],
        dependencies: Sequence[Dependency],
        chemin: Path,
        data_version: str | None = None,
    ) -> None:
        if not chemin.with_suffix(".npz").exists():
            raise FileNotFoundError(chemin.with_suffix(".npz"))
        self.reseau, self.meta = Reseau.charger(chemin)
        # Graphe changé (nouveau fetch, nouveaux liens) : les mesures du test ne valent
        # plus, on demande un nouvel entraînement plutôt que de prédire sans garantie.
        if (data_version and self.meta.get("data_version") != data_version) or [
            n.id for n in nodes
        ] != self.meta["ids"]:
            raise ValueError(
                "Le graphe a changé depuis l'entraînement du GNN : "
                "relancer « cascadelab gnn entrainer »."
            )
        self.donnees = preparer(nodes, dependencies, types=self.meta["types"])

    def simulate(self, scenario: Scenario) -> Impact:
        t0 = time.perf_counter()
        if scenario.events:
            raise ValueError(
                "Le GNN ne prend que des pannes de sites, pas d'événement local : "
                "utiliser le Monte-Carlo."
            )
        if scenario.state.value != self.meta["etat"]:
            raise ValueError(f"Le GNN est entraîné pour l'état « {self.meta['etat']} » seulement.")
        index = self.donnees.index
        try:
            depart = sorted({index[f.node_id] for f in scenario.failures})
        except KeyError as e:
            raise KeyError(f"Site inconnu dans le scénario : {e.args[0]!r}") from e
        p = self.reseau.predire(self.donnees.graphe, self.donnees.entrees([depart]))[:, 0]
        proba: dict[str, float] = {}
        modes: dict[str, FailureMode] = {}
        for k, i in enumerate(self.donnees.ids):
            if k in depart:
                proba[i], modes[i] = 1.0, FailureMode.INITIALE
            elif p[k] >= SEUIL:
                proba[i], modes[i] = float(p[k]), FailureMode.CASCADE
            else:
                proba[i] = 0.0
        return Impact(
            scenario=scenario.name,
            failure_probability=proba,
            failure_mode=modes,
            model=self.name,
            runtime_ms=(time.perf_counter() - t0) * 1000,
            seed=scenario.seed,
        )
