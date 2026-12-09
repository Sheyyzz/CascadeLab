"""Nombre de personnes touchées par un scénario.

Mühlhofer et al. (2023), RESS 234:109194, § 2.1.2 : la population est représentée par des
nœuds d'usagers finaux (« people »), reliés aux services par les mêmes règles que
les autres liens ; une personne perd l'accès au service quand le service tombe, et
l'impact se compte en nombre de personnes sans service. Ici, un nœud « people » est
un hectare STATPOP de l'OFS (source `ofs`), avec ses habitants n_i.

Avec le Monte-Carlo, p_i est la part des tirages où l'hectare i est sans service.
Le nombre attendu de personnes touchées est l'espérance de la somme (linéarité) :

    E[N] = Σ_i p_i · n_i

Protection des données de l'OFS : une case publiée à 3 compte 1 à 3 habitants.
D'où une fourchette :

    min = Σ_i p_i · (1 si masquée, sinon n_i)
    max = Σ_i p_i · n_i      (valeurs publiées)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from cascadelab.core.model import Layer, Node


def people_affected(nodes: Iterable[Node], failure_probability: Mapping[str, float]) -> dict:
    """Fourchette {min, max} du nombre attendu de personnes touchées."""
    low = high = 0.0
    for n in nodes:
        if n.layer is not Layer.POPULATION or "habitants" not in n.attrs:
            continue
        p = failure_probability.get(n.id, 0.0)
        if p == 0:
            continue
        habitants = float(n.attrs["habitants"])  # type: ignore[arg-type]
        high += p * habitants
        low += p * (1.0 if n.attrs.get("masque") else habitants)
    return {"min": round(low, 1), "max": round(high, 1)}
