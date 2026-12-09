"""Moteur de cascade Monte-Carlo, vectorisé avec numpy.

Chaque étape reprend une méthode publiée (références complètes dans docs/moteur.md) :

1. Pannes de départ : chaque `Failure` fait tomber son site à `at_min`
   (mode INITIALE). Chaque `LocalEvent` touche chaque site dans son rayon avec
   sa probabilité, au même instant : panne à cause commune (Rinaldi et al. 2001).
2. Chaque dépendance u → v de type « panne », active dans l'état simulé, est
   tirée une fois par tirage : elle transmet la panne avec la probabilité p_uv.
   C'est le modèle en cascade indépendante (Kempe, Kleinberg, Tardos 2003).
3. Avec un délai d_uv par lien, le site v tombe à l'instant

       t_v = min_{chemins q des sites de départ à v} Σ_{(j,l) ∈ q} d_jl

   sur les liens tirés : la propriété du plus court chemin du modèle en cascade
   indépendante en temps continu (Du, Song, Gomez-Rodriguez, Zha 2013, éq. 3),
   ici avec des délais fixes. Calcul par relaxations successives
   t ← min(t0, t_u + d_uv), comme l'algorithme de Bellman-Ford (Bellman 1958).
4. Groupe redondant de n liens vers v (`group`, `min_sources` = θ) : v tombe
   quand moins de θ sources marchent encore (règle de seuil de Mühlhofer et al.
   2023). C'est un système « θ parmi n » : il tombe à la (n − θ + 1)-ième panne,
   donc t_v est le (n − θ + 1)-ième plus petit temps d'arrivée (Barlow et
   Proschan 1975, systèmes k-sur-n).
5. Un site compte comme en panne si t_v ≤ horizon.
6. Remise en service, quand une panne a une durée (`Failure.duration_min`,
   par défaut le CAIDI publié par l'ElCom pour l'électricité, voir
   engine/reparation.py) : l'état de chaque site suit celui de ses sources,
   comme dans le modèle à flux binaires de Mühlhofer et al. (2023) : v est en
   panne tant qu'une de ses sources simples est en panne, ou tant qu'au moins
   n − θ + 1 sources de son groupe le sont. Le retour d'une source arrive à v
   avec le même délai d_uv que sa panne. Le calcul suit les changements d'état
   dans l'ordre du temps (simulation à événements discrets) ; il redonne
   exactement t_v quand toutes les durées sont inconnues.

Sur N tirages, P̂(v) = k_v / N, avec l'intervalle de confiance à 95 % de Wilson
(1927), recommandé par Brown, Cai et DasGupta (2001). Le délai avant panne est
la médiane de t_v sur les tirages où v tombe.

Les liens d'escalade (réparation allongée) ne sont pas simulés à l'étape 1.
"""

from __future__ import annotations

import heapq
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
    """Intervalle de Wilson (1927) pour une proportion k/n.

    (p̂ + z²/2n ± z·√(p̂(1−p̂)/n + z²/4n²)) / (1 + z²/n)
    """
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z / denom * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, centre - half), min(1.0, centre + half))


def _timeline(
    own: list[list[tuple[float, float]]],
    out_edges: list[list[int]],
    tgt: np.ndarray,
    delay: np.ndarray,
    active: np.ndarray,
    edge_group: np.ndarray,
    group_target: list[int],
    group_k: list[int],
    groups_of: list[list[int]],
    horizon: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Un tirage, en suivant les changements d'état dans l'ordre du temps.

    `own[v]` : intervalles [début, fin) où v est en panne par lui-même (panne de
    départ ou événement local ; fin = inf si la durée est inconnue).
    Rend, pour chaque site, l'instant de sa première panne et celui de sa
    remise en service qui suit (inf si aucune avant l'horizon).
    """
    n = len(own)
    own_cnt = [0] * n
    single_cnt = [0] * n
    gcnt = [0] * len(group_k)
    down = [False] * n
    first = np.full(n, np.inf)
    back = np.full(n, np.inf)
    heap: list[tuple[float, int, int, int, int]] = []  # (temps, ordre, genre, indice, ±1)
    seq = 0
    for v, intervals in enumerate(own):
        for a, b in intervals:
            heap.append((a, seq, 0, v, 1))
            seq += 1
            if math.isfinite(b):
                heap.append((b, seq, 0, v, -1))
                seq += 1
    heapq.heapify(heap)
    while heap and heap[0][0] <= horizon:
        tau = heap[0][0]
        touched: set[int] = set()
        while heap and heap[0][0] == tau:
            _, _, genre, i, delta = heapq.heappop(heap)
            if genre == 0:
                own_cnt[i] += delta
                touched.add(i)
            else:
                g = int(edge_group[i])
                if g < 0:
                    single_cnt[int(tgt[i])] += delta
                else:
                    gcnt[g] += delta
                touched.add(int(tgt[i]))
        for v in sorted(touched):
            new = (
                own_cnt[v] > 0
                or single_cnt[v] > 0
                or any(gcnt[g] >= group_k[g] for g in groups_of[v])
            )
            if new == down[v]:
                continue
            down[v] = new
            if new and not math.isfinite(first[v]):
                first[v] = tau
            elif not new and math.isfinite(first[v]) and not math.isfinite(back[v]):
                back[v] = tau
            for e in out_edges[v]:
                if active[e]:
                    heapq.heappush(heap, (tau + float(delay[e]), seq, 1, e, 1 if new else -1))
                    seq += 1
    return first, back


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
        hits: list[tuple[np.ndarray, int, float, float]] = []  # (tirages touchés, site, début, fin)
        for ev in scenario.events:
            for j, n in enumerate(self.nodes):
                if ev.layers is not None and n.layer not in ev.layers:
                    continue
                if distance_m(ev.lon, ev.lat, n.lon, n.lat) > ev.radius_m:
                    continue
                hit = rng.random(n_runs) < ev.probability
                t_event[hit, j] = np.minimum(t_event[hit, j], ev.at_min)
                end = inf if ev.duration_min is None else ev.at_min + ev.duration_min
                hits.append((hit, j, ev.at_min, end))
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
        out_at_start: set[int] = set()
        for (j, _), idx in groups.items():
            min_sources = max(1, int(getattr(edges[idx[0]], "min_sources", 1)))
            k = len(idx) - min_sources + 1
            if k <= 0:
                # Moins de sources que θ : hors service dès le départ, avant toute
                # panne du scénario (Mühlhofer et al. 2023, annexe A).
                out_at_start.add(j)
                continue
            group_k.append((j, np.array(idx, dtype=np.int64), k))
        for j in out_at_start:
            t0[:, j] = np.minimum(t0[:, j], 0.0)
            initial[j] = True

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

        # 3 bis. remise en service : seulement si une panne a une durée connue
        restored = np.full((n_runs, n_nodes), inf)
        finite = any(f.duration_min is not None for f in scenario.failures) or any(
            math.isfinite(h[3]) for h in hits
        )
        if finite:
            t, restored = self._timelines(
                scenario, n_runs, edges, tgt, delay, active, group_k, out_at_start, hits
            )

        # 4. résultats
        failed = t <= scenario.horizon_min
        counts = failed.sum(axis=0)
        ids = [n.id for n in self.nodes]
        prob_fail = {ids[j]: float(counts[j] / n_runs) for j in range(n_nodes)}
        ci = {ids[j]: wilson_interval(int(counts[j]), n_runs) for j in range(n_nodes)}
        ttf = {
            ids[j]: float(np.median(t[failed[:, j], j])) for j in range(n_nodes) if counts[j] > 0
        }
        came_back = failed & (restored <= scenario.horizon_min)
        n_back = came_back.sum(axis=0)
        restored_at = {
            ids[j]: float(np.median(restored[came_back[:, j], j]))
            for j in range(n_nodes)
            if n_back[j] > 0
        }
        restored_share = (
            {ids[j]: float(n_back[j] / counts[j]) for j in range(n_nodes) if counts[j] > 0}
            if finite
            else {}
        )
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
            out_of_service_at_start=sorted(ids[j] for j in out_at_start),
            seed=seed,
            restored_at_min=restored_at,
            restored_share=restored_share,
        )

    def _timelines(
        self,
        scenario: Scenario,
        n_runs: int,
        edges: list[Dependency],
        tgt: np.ndarray,
        delay: np.ndarray,
        active: np.ndarray,
        group_k: list[tuple[int, np.ndarray, int]],
        out_at_start: set[int],
        hits: list[tuple[np.ndarray, int, float, float]],
    ) -> tuple[np.ndarray, np.ndarray]:
        """Panne et remise en service de chaque site, tirage par tirage (étape 6).

        Les tirages identiques (mêmes liens tirés, mêmes sites touchés) ne sont
        calculés qu'une fois.
        """
        n_nodes = len(self.nodes)
        out_edges: list[list[int]] = [[] for _ in range(n_nodes)]
        for e, d in enumerate(edges):
            out_edges[self.index[d.source]].append(e)
        edge_group = np.full(len(edges), -1, dtype=np.int64)
        group_target, ks = [], []
        groups_of: list[list[int]] = [[] for _ in range(n_nodes)]
        for g, (j, idx, k) in enumerate(group_k):
            edge_group[idx] = g
            group_target.append(j)
            ks.append(k)
            groups_of[j].append(g)
        # liens d'un groupe hors service dès le départ : sans effet (site déjà en panne)
        for e, d in enumerate(edges):
            if d.group is not None and edge_group[e] < 0:
                edge_group[e] = len(ks)
        ks.append(10**9)

        base: list[list[tuple[float, float]]] = [[] for _ in range(n_nodes)]
        for f in scenario.failures:
            j = self.index[f.node_id]
            end = np.inf if f.duration_min is None else f.at_min + f.duration_min
            base[j].append((f.at_min, end))
        for j in out_at_start:
            base[j].append((0.0, np.inf))

        first = np.full((n_runs, n_nodes), np.inf)
        back = np.full((n_runs, n_nodes), np.inf)
        cache: dict[bytes, tuple[np.ndarray, np.ndarray]] = {}
        for r in range(n_runs):
            key = active[r].tobytes() + bytes(bool(h[0][r]) for h in hits)
            if key not in cache:
                own = [list(x) for x in base]
                for hit, j, a, b in hits:
                    if hit[r]:
                        own[j].append((a, b))
                cache[key] = _timeline(
                    own,
                    out_edges,
                    tgt,
                    delay,
                    active[r],
                    edge_group,
                    group_target,
                    ks,
                    groups_of,
                    scenario.horizon_min,
                )
            first[r], back[r] = cache[key]
        return first, back
