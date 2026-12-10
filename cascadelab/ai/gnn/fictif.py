"""Ville fictive pour essayer le GNN sans données réelles (tests, `--fictif`).

Les sites sont tirés au hasard dans un carré de 4 km et reliés au plus proche,
comme les règles de config/dependency_rules.yaml (Voronoï, N-1 des hôpitaux).
Rien de cette ville n'est réel : elle sert seulement à vérifier que le GNN
apprend à imiter le moteur.
"""

from __future__ import annotations

import numpy as np

from cascadelab.core.model import Dependency, DependencyType, Layer, Node

PHY = DependencyType.PHYSIQUE


def ville_fictive(graine: int = 0, hectares: int = 150) -> tuple[list[Node], list[Dependency]]:
    rng = np.random.default_rng(graine)

    def sites(prefixe: str, n: int, layer: Layer, kind: str) -> list[Node]:
        lon = 6.60 + rng.random(n) * 0.05
        lat = 46.50 + rng.random(n) * 0.04
        return [
            Node(f"{prefixe}{k}", layer, kind, float(lon[k]), float(lat[k]), name=f"{prefixe}{k}")
            for k in range(n)
        ]

    ht = sites("ht", 4, Layer.ENERGIE, "substation_ht")
    postes = sites("poste", 40, Layer.ENERGIE, "substation")
    pompes = sites("pompe", 8, Layer.EAU, "water_pumping")
    hopitaux = sites("hopital", 3, Layer.SANTE_SECOURS, "hospital")
    antennes = sites("antenne", 30, Layer.TELECOMS, "antenna")
    cases = sites("ha", hectares, Layer.POPULATION, "hectare")

    def proches(cible: Node, sources: list[Node], k: int = 1) -> list[Node]:
        d = [(c.lon - cible.lon) ** 2 + (c.lat - cible.lat) ** 2 for c in sources]
        return [sources[i] for i in np.argsort(d)[:k]]

    deps: list[Dependency] = []
    for cibles, sources, regle in (
        (postes, ht, "poste-ht"),
        (pompes, postes, "pompe-poste"),
        (antennes, postes, "antenne-poste"),
        (cases, postes, "hectare-poste"),
    ):
        for c in cibles:
            s = proches(c, sources)[0]
            deps.append(Dependency(s.id, c.id, PHY, rule=regle))
    for h in hopitaux:  # N-1 : deux postes HT, tombe quand aucun ne marche (θ = 1)
        for s in proches(h, ht, 2):
            deps.append(Dependency(s.id, h.id, PHY, rule="hopital-ht", group="ht", min_sources=1))
        deps.append(Dependency(proches(h, pompes)[0].id, h.id, PHY, rule="hopital-eau"))
    nodes = ht + postes + pompes + hopitaux + antennes + cases
    return nodes, deps
