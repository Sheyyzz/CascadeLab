"""Moteur de cascade Monte-Carlo, vectorisé avec numpy.

Modèle (un tirage parmi N) :

1. Pannes de départ : chaque `Failure` fait tomber son site à `at_min`
   (mode INITIALE). Chaque `LocalEvent` touche chaque site dans son rayon avec
   sa probabilité, tous au même instant (mode CAUSE_COMMUNE, Rinaldi 2001).
2. Chaque dépendance u → v de type « panne », active dans l'état simulé, est
   tirée une fois : elle transmet la panne avec la probabilité p_uv (Bernoulli).
3. Le site v tombe à l'instant

       t_v = min_{u : lien actif} (t_u + d_uv)

   c'est-à-dire le plus court chemin en temps sur les liens actifs (modèle en
   cascade indépendante avec délais). Pour un groupe redondant (`group`,
   `min_sources`, Mühlhofer et al. 2023) de n liens vers v, v tombe quand il lui
   reste moins de `min_sources` sources en marche : t_v est le k-ième plus petit
   temps d'arrivée du groupe, avec k = n − min_sources + 1.
4. Un site compte comme en panne si t_v ≤ horizon.

Sur N tirages, la probabilité de panne est estimée par P̂(v) = k_v / N, avec un
intervalle de confiance à 95 % de Wilson. Le délai avant panne est la médiane
de t_v sur les tirages où v tombe.

Les liens d'escalade (réparation allongée) ne sont pas simulés à l'étape 1.
"""

from __future__ import annotations

import math
import secrets
import time
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np

from cascadelab.core.geo import distance_m
from cascadelab.core.model import (
    Dependency,
    DependencyEffect,
    FailureMode,
    Impact,
    Node,
    Scenario,
)
from cascadelab.engine.risk import Edge, ImpactProfile, dependency_risk_paths, load_impact_profiles

Z_95 = 1.959963984540054  # quantile 97,5 % de la loi normale


def wilson_interval(k: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """Intervalle de Wilson (1927) pour une proportion k/n."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z / denom * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, centre - half), min(1.0, centre + half))


class MonteCarloModel:
    """Implémente `CascadeModel` : un scénario en entrée, un `Impact` en sortie."""

    name = "monte_carlo"

    def __init__(
        self,
        nodes: Iterable[Node],
        dependencies: Iterable[Dependency],
        impact_conf: Mapping[str, Any] | None = None,
        max_path_depth: int = 6,
        top_paths: int = 20,
    ) -> None:
        self.nodes = list(nodes)
        self.dependencies = list(dependencies)
        self.index = {n.id: i for i, n in enumerate(self.nodes)}
        if len(self.index) != len(self.nodes):
            raise ValueError("Identifiants de sites en double dans le graphe.")
        self.profiles = load_impact_profiles(impact_conf or {})
        self.max_path_depth = max_path_depth
        self.top_paths = top_paths

    # -- préparation ------------------------------------------------------

    def _active_edges(self, scenario: Scenario) -> list[Dependency]:
        return [
            d
            for d in self.dependencies
            if d.effect is DependencyEffect.PANNE
            and scenario.state in d.states
            and d.source in self.index
            and d.target in self.index
        ]

    def _profile(self, node_id: str) -> ImpactProfile:
        kind = self.nodes[self.index[node_id]].kind
        return self.profiles.get(kind, self.profiles["default"])

    # -- simulation -------------------------------------------------------

    def simulate(self, scenario: Scenario) -> Impact:
        t_start = time.perf_counter()
        # graine tirée au hasard si le scénario n'en donne pas, et rendue dans l'Impact
        seed = scenario.seed if scenario.seed is not None else secrets.randbits(32)
        rng = np.random.default_rng(seed)
        n_runs, n_nodes = scenario.n_runs, len(self.nodes)
        inf = np.inf

        # 1. pannes de départ
        t0 = np.full((n_runs, n_nodes), inf)
        initial = np.zeros(n_nodes, dtype=bool)
        for f in scenario.failures:
            if f.node_id not in self.index:
                raise KeyError(f"Site inconnu dans le scénario : {f.node_id!r}")
            j = self.index[f.node_id]
            t0[:, j] = np.minimum(t0[:, j], f.at_min)
            initial[j] = True
        t_event = np.full((n_runs, n_nodes), inf)
        for ev in scenario.events:
            for j, n in enumerate(self.nodes):
                if ev.layers is not None and n.layer not in ev.layers:
                    continue
                if distance_m(ev.lon, ev.lat, n.lon, n.lat) > ev.radius_m:
                    continue
                hit = rng.random(n_runs) < ev.probability
                t_event[hit, j] = np.minimum(t_event[hit, j], ev.at_min)
        t0 = np.minimum(t0, t_event)

        # 2. tirage des liens
        edges = self._active_edges(scenario)
        src = np.array([self.index[d.source] for d in edges], dtype=np.int64)
        tgt = np.array([self.index[d.target] for d in edges], dtype=np.int64)
        delay = np.array([d.delay_min for d in edges], dtype=float)
        prob = np.array([d.probability for d in edges], dtype=float)
        active = rng.random((n_runs, len(edges))) < prob

        # groupes redondants : (cible, groupe) -> indices des liens
        groups: dict[tuple[int, str], list[int]] = {}
        single: list[int] = []
        for e, d in enumerate(edges):
            g = getattr(d, "group", None)
            if g is None:
                single.append(e)
            else:
                groups.setdefault((int(tgt[e]), str(g)), []).append(e)
        single_idx = np.array(single, dtype=np.int64)
        group_k: list[tuple[int, np.ndarray, int]] = []
        for (j, _), idx in groups.items():
            min_sources = max(1, int(getattr(edges[idx[0]], "min_sources", 1)))
            k = max(1, len(idx) - min_sources + 1)
            if k > len(idx):
                continue  # min_sources > n : le groupe ne peut pas faire tomber la cible
            group_k.append((j, np.array(idx, dtype=np.int64), k))

        # 3. temps de panne : point fixe t = min(t0, f(t)), décroissant, ≤ n_nodes + 1 tours
        t = t0.copy()
        for _ in range(n_nodes + 1):
            arrival = np.where(active, t[:, src] + delay, inf) if len(edges) else None
            new = t0.copy()
            if arrival is not None and len(single_idx):
                np.minimum.at(new.T, tgt[single_idx], arrival[:, single_idx].T)
            for j, idx, k in group_k:
                kth = np.partition(arrival[:, idx], k - 1, axis=1)[:, k - 1]
                new[:, j] = np.minimum(new[:, j], kth)
            if np.array_equal(new, t):
                break
            t = new

        # 4. résultats
        failed = t <= scenario.horizon_min
        counts = failed.sum(axis=0)
        ids = [n.id for n in self.nodes]
        prob_fail = {ids[j]: float(counts[j] / n_runs) for j in range(n_nodes)}
        ci = {ids[j]: wilson_interval(int(counts[j]), n_runs) for j in range(n_nodes)}
        ttf = {
            ids[j]: float(np.median(t[failed[:, j], j])) for j in range(n_nodes) if counts[j] > 0
        }
        modes: dict[str, FailureMode] = {}
        by_event = failed & (t_event <= t) & ~initial[None, :]
        for j in range(n_nodes):
            if counts[j] == 0:
                continue
            if initial[j]:
                modes[ids[j]] = FailureMode.INITIALE
                continue
            c = Counter(
                {
                    FailureMode.CAUSE_COMMUNE: int(by_event[:, j].sum()),
                    FailureMode.CASCADE: int(counts[j] - by_event[:, j].sum()),
                }
            )
            modes[ids[j]] = c.most_common(1)[0][0]

        # Risque de Stergiopoulos et al. (2016), à l'horizon, depuis les pannes initiales
        starts = {f.node_id: f.at_min for f in scenario.failures}
        for j in range(n_nodes):  # sites touchés par un événement local dans un tirage au moins
            if np.isfinite(t_event[:, j]).any() and ids[j] not in starts:
                starts[ids[j]] = float(t_event[np.isfinite(t_event[:, j]), j].min())
        paths = dependency_risk_paths(
            starts,
            [Edge(d.source, d.target, d.probability, d.delay_min) for d in edges],
            {i: self._profile(i) for i in ids},
            at_min=scenario.horizon_min,
            max_depth=self.max_path_depth,
        )

        return Impact(
            scenario=scenario.name,
            failure_probability=prob_fail,
            failure_mode=modes,
            model=self.name,
            runtime_ms=(time.perf_counter() - t_start) * 1000,
            confidence_95=ci,
            time_to_failure_min=ttf,
            risk_paths=[p.as_dict() for p in paths[: self.top_paths]],
            n_runs=n_runs,
            seed=seed,
        )
