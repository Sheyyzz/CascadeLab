"""Jeu d'entraînement, entraînement et évaluation du GNN (docs/gnn.md).

1. Données : le graphe de la ville (sites + liens estimés) et, pour chaque
   scénario, les sites en panne au départ. Chaque scénario devient un exemple,
   comme chaque scénario de Cascades devient une instance de PowerGraph
   (Varbella et al. 2024, annexe A.3).
2. Scénarios : toutes les pannes simples (N-1) des sites qui ont au moins un
   lien sortant, puis des paires de pannes (N-2) tirées au hasard : « single or
   multiple initial failures », pannes tirées par Monte-Carlo (PowerGraph,
   annexe A.3 ; Varbella et al. 2023).
3. Étiquettes : la probabilité de panne de chaque site donnée par le moteur
   Monte-Carlo du projet (engine/monte_carlo.py). Le GNN apprend à l'imiter.
4. Réglages de PowerGraph (§ 4) : découpage 85 / 5 / 10 %, lots de 32
   scénarios, Adam à 10⁻³, 50 époques, taux réduit quand la mesure de
   validation stagne (ReduceLROnPlateau, réglages par défaut de PyTorch :
   facteur 0,1, patience 10), recherche sur grille du nombre de couches
   (1, 2, 3) et de la largeur (8, 16, 32), choix par exactitude équilibrée
   (Brodersen et al. 2010) sur la validation.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import numpy as np

from cascadelab.ai.gnn.reseau import Adam, Graphe, Reseau
from cascadelab.core.model import (
    Dependency,
    DependencyEffect,
    Failure,
    Layer,
    Node,
    OperatingState,
    Scenario,
)
from cascadelab.engine.monte_carlo import MonteCarloModel

SOURCES = [
    "Varbella, Amara, Gjorgiev, El-Assady, Sansavini (2024). PowerGraph. NeurIPS 2024 "
    "Datasets and Benchmarks. arXiv:2402.02827",
    "Varbella, Gjorgiev, Sansavini (2023). RESS 237:109341. doi:10.1016/j.ress.2023.109341",
    "Hu et al. (2020). Strategies for pre-training graph neural networks. ICLR 2020",
    "Kingma, Ba (2015). Adam. ICLR 2015",
    "Brodersen et al. (2010). The balanced accuracy and its posterior distribution. ICPR",
    "Lin, Goyal, Girshick, He, Dollár (2017). Focal loss for dense object detection. ICCV",
]


# -- graphe → tableaux ---------------------------------------------------------


@dataclass
class Donnees:
    """Le graphe sous forme de tableaux, et le vocabulaire des entrées."""

    ids: list[str]
    couches: list[str]
    types: list[str]
    graphe: Graphe
    statiques: np.ndarray  # (N, S) couche et type de site, en un-parmi-n

    @property
    def index(self) -> dict[str, int]:
        return {i: k for k, i in enumerate(self.ids)}

    def entrees(self, pannes: Sequence[Sequence[int]]) -> np.ndarray:
        """(N, B, 1 + S) : 1 si le site est en panne au départ, puis ses attributs."""
        n, b = len(self.ids), len(pannes)
        x = np.zeros((n, b, 1 + self.statiques.shape[1]))
        x[:, :, 1:] = self.statiques[:, None, :]
        for s, idx in enumerate(pannes):
            x[list(idx), s, 0] = 1.0
        return x


def liens_actifs(
    nodes: Sequence[Node], deps: Iterable[Dependency], etat: OperatingState
) -> list[Dependency]:
    """Les liens que le moteur suit : effet « panne », actifs dans l'état simulé."""
    ids = {n.id for n in nodes}
    return [
        d
        for d in deps
        if d.effect is DependencyEffect.PANNE
        and etat in d.states
        and d.source in ids
        and d.target in ids
    ]


def preparer(
    nodes: Sequence[Node],
    deps: Iterable[Dependency],
    etat: OperatingState = OperatingState.NORMAL,
    types: list[str] | None = None,
) -> Donnees:
    """Attributs des liens : [p, 1/n, θ/n], avec n le nombre de sources du groupe
    redondant du lien et θ = min_sources (n = θ = 1 pour un lien seul). Ce sont
    les paramètres du moteur (Mühlhofer et al. 2023), rien d'ajouté."""
    ids = [n.id for n in nodes]
    index = {i: k for k, i in enumerate(ids)}
    actifs = liens_actifs(nodes, deps, etat)
    taille = Counter((d.target, d.group) for d in actifs if d.group is not None)
    attrs = []
    for d in actifs:
        n = taille[(d.target, d.group)] if d.group is not None else 1
        theta = d.min_sources if d.group is not None else 1
        attrs.append([d.probability, 1 / n, theta / n])
    graphe = Graphe(
        n_sites=len(ids),
        src=np.array([index[d.source] for d in actifs], dtype=np.int64),
        tgt=np.array([index[d.target] for d in actifs], dtype=np.int64),
        attrs=np.array(attrs, dtype=float).reshape(-1, 3),
    )
    couches = [c.value for c in Layer]
    types = types if types is not None else sorted({n.kind for n in nodes})
    stat = np.zeros((len(ids), len(couches) + len(types)))
    for k, n in enumerate(nodes):
        stat[k, couches.index(n.layer.value)] = 1.0
        if n.kind in types:  # type inconnu à l'entraînement : aucune case
            stat[k, len(couches) + types.index(n.kind)] = 1.0
    return Donnees(ids, couches, types, graphe, stat)


# -- scénarios et étiquettes ------------------------------------------------------


def scenarios(donnees: Donnees, n_paires: int | None, rng: np.random.Generator) -> list[tuple]:
    """Pannes N-1 de chaque site qui a un lien sortant, puis `n_paires` paires N-2."""
    candidats = sorted(set(donnees.graphe.src.tolist()))
    out: list[tuple] = [(i,) for i in candidats]
    n_paires = len(candidats) if n_paires is None else n_paires
    if len(candidats) >= 2:
        vues = set()
        essais = 0
        while len(vues) < n_paires and essais < 20 * n_paires:
            essais += 1
            a, b = sorted(rng.choice(candidats, size=2, replace=False).tolist())
            vues.add((a, b))
        out += sorted(vues)
    return out


def etiquettes(
    nodes: Sequence[Node],
    deps: Sequence[Dependency],
    donnees: Donnees,
    pannes: Sequence[tuple],
    n_tirages: int,
    graine: int,
    etat: OperatingState = OperatingState.NORMAL,
    progres: Callable[[int, int], None] | None = None,
) -> tuple[np.ndarray, float]:
    """(N, B) probabilités de panne du Monte-Carlo, et durée moyenne d'un scénario (ms)."""
    mc = MonteCarloModel(nodes, deps)
    y = np.zeros((len(donnees.ids), len(pannes)))
    duree = 0.0
    for s, idx in enumerate(pannes):
        sc = Scenario(
            name=f"gnn-{s}",
            city="",
            failures=tuple(Failure(donnees.ids[i]) for i in idx),
            n_runs=n_tirages,
            seed=graine + s,
            state=etat,
        )
        t0 = time.perf_counter()
        impact = mc.simulate(sc)
        duree += time.perf_counter() - t0
        y[:, s] = [impact.failure_probability[i] for i in donnees.ids]
        if progres:
            progres(s + 1, len(pannes))
    return y, 1000 * duree / max(len(pannes), 1)


def masque(donnees: Donnees, pannes: Sequence[tuple]) -> np.ndarray:
    """Sites comptés dans la perte et les mesures : tous sauf les pannes de départ."""
    m = np.ones((len(donnees.ids), len(pannes)))
    for s, idx in enumerate(pannes):
        m[list(idx), s] = 0.0
    return m


# -- mesures ---------------------------------------------------------------------


def mesures(p: np.ndarray, y: np.ndarray, m: np.ndarray) -> dict[str, float]:
    """Exactitude, exactitude équilibrée (Brodersen et al. 2010) au seuil 0,5, et
    erreur absolue moyenne sur les probabilités."""
    sel = m > 0
    pred, vrai = p[sel] >= 0.5, y[sel] >= 0.5
    taux = []
    for classe in (True, False):
        n = (vrai == classe).sum()
        if n:
            taux.append(float(((pred == classe) & (vrai == classe)).sum() / n))
    return {
        "exactitude": float((pred == vrai).mean()) if sel.any() else 1.0,
        "exactitude_equilibree": float(np.mean(taux)) if taux else 1.0,
        "erreur_abs_moyenne": float(np.abs(p[sel] - y[sel]).mean()) if sel.any() else 0.0,
        "sites_en_panne": int(vrai.sum()),
        "sites_comptes": int(sel.sum()),
    }


# -- entraînement -----------------------------------------------------------------


@dataclass
class Reglages:
    """Valeurs de PowerGraph (Varbella et al. 2024, § 4), modifiables dans config/gnn.yaml."""

    couches: list[int] = field(default_factory=lambda: [1, 2, 3])
    neurones: list[int] = field(default_factory=lambda: [8, 16, 32])
    epoques: int = 50
    lot: int = 32
    taux: float = 1e-3
    decoupage: tuple[float, float, float] = (0.85, 0.05, 0.10)
    # ReduceLROnPlateau, valeurs par défaut de PyTorch
    facteur: float = 0.1
    patience: int = 10
    # Taille de la liste de pannes N-2 : libre dans PowerGraph (« we define the size
    # of the outage list ») ; c'est un budget de calcul, pas un paramètre du modèle.
    n_paires: int | None = 1000
    n_tirages: int = 1000  # tirages Monte-Carlo par scénario (défaut de `simulate`)
    graine: int = 42

    @classmethod
    def depuis(cls, conf: dict[str, Any]) -> Reglages:
        r = cls()
        for k, v in (conf or {}).items():
            if hasattr(r, k):
                setattr(r, k, tuple(v) if k == "decoupage" else v)
        return r


def entrainer_un(
    donnees: Donnees,
    x: np.ndarray,
    y: np.ndarray,
    m: np.ndarray,
    i_train: np.ndarray,
    i_val: np.ndarray,
    couches: int,
    neurones: int,
    r: Reglages,
) -> tuple[Reseau, dict[str, float]]:
    """Un réseau, gardé à l'époque de meilleure exactitude équilibrée en validation."""
    rng = np.random.default_rng(r.graine)
    net = Reseau(x.shape[2], donnees.graphe.attrs.shape[1], couches, neurones, r.graine)
    # Biais de sortie initialisé à log(π / (1 − π)), π = part des sites en panne dans
    # l'entraînement (« prior » de Lin et al. 2017, § 4.1) : classes très déséquilibrées.
    pi = float((y[:, i_train] * m[:, i_train]).sum() / max(m[:, i_train].sum(), 1))
    pi = min(max(pi, 1e-4), 1 - 1e-4)
    net.p["b"] = np.array([np.log(pi / (1 - pi))])
    opt = Adam(net.p, r.taux)
    g = donnees.graphe
    meilleur, poids, attente = (-1.0, -np.inf), dict(net.p), 0
    hist = []
    for _ in range(r.epoques):
        ordre = rng.permutation(i_train)
        for k in range(0, len(ordre), r.lot):
            b = ordre[k : k + r.lot]
            _, grads = net.perte(g, x[:, b], y[:, b], m[:, b])
            opt.pas(net.p, grads)
        perte_val, _ = net.perte(g, x[:, i_val], y[:, i_val], m[:, i_val])
        val = mesures(net.predire(g, x[:, i_val]), y[:, i_val], m[:, i_val])
        # exactitude équilibrée d'abord ; à égalité, la plus petite perte de validation
        score = (val["exactitude_equilibree"], -perte_val)
        hist.append(val["exactitude_equilibree"])
        if score > meilleur:
            meilleur, poids, attente = score, {k: v.copy() for k, v in net.p.items()}, 0
        else:
            attente += 1
            if attente > r.patience:  # ReduceLROnPlateau
                opt.taux *= r.facteur
                attente = 0
    net.p = poids
    return net, {"validation": meilleur[0], "perte_validation": -meilleur[1], "historique": hist}


@dataclass
class Resultat:
    reseau: Reseau
    meta: dict[str, Any]


def entrainer(
    nodes: Sequence[Node],
    deps: Sequence[Dependency],
    reglages: Reglages | None = None,
    data_version: str = "",
    log: Callable[[str], None] = lambda _m: None,
) -> Resultat:
    """Génère les scénarios, les étiquette avec le Monte-Carlo, entraîne la grille,
    garde le meilleur réseau et le compare au Monte-Carlo sur le jeu de test."""
    r = reglages or Reglages()
    rng = np.random.default_rng(r.graine)
    nodes, deps = list(nodes), list(deps)
    donnees = preparer(nodes, deps)
    if len(donnees.graphe.src) == 0:
        raise ValueError("Aucun lien de panne dans le graphe : lancer d'abord `cascadelab liens`.")
    pannes = scenarios(donnees, r.n_paires, rng)
    n1 = sum(len(p) == 1 for p in pannes)
    log(f"{len(pannes)} scénarios : {n1} pannes simples (N-1), {len(pannes) - n1} paires (N-2)")
    # Tous les liens à p = 1 : la cascade est déterministe, un tirage donne le résultat exact.
    actifs = liens_actifs(nodes, deps, OperatingState.NORMAL)
    tirages = 1 if all(d.probability == 1.0 for d in actifs) else r.n_tirages
    log(f"Étiquettes : moteur Monte-Carlo, {tirages} tirage(s) par scénario…")
    y, _ = etiquettes(nodes, deps, donnees, pannes, tirages, r.graine)
    x, m = donnees.entrees(pannes), masque(donnees, pannes)

    n = len(pannes)
    if n < 3:
        raise ValueError(f"Trop peu de scénarios ({n}) pour entraîner, valider et tester.")
    ordre = rng.permutation(n)
    # au moins un scénario en validation et un en test, même sur un très petit graphe
    a = min(int(round(r.decoupage[0] * n)), n - 2)
    b = min(a + max(1, int(round(r.decoupage[1] * n))), n - 1)
    i_train, i_val, i_test = ordre[:a], ordre[a:b], ordre[b:]
    log(f"Découpage : {len(i_train)} entraînement, {len(i_val)} validation, {len(i_test)} test")

    grille, best = [], None
    for c in r.couches:
        for n in r.neurones:
            t0 = time.perf_counter()
            net, info = entrainer_un(donnees, x, y, m, i_train, i_val, c, n, r)
            grille.append(
                {
                    "couches": c,
                    "neurones": n,
                    "validation": info["validation"],
                    "secondes": time.perf_counter() - t0,
                }
            )
            log(
                f"  {c} couche(s) × {n:>2} neurones : exactitude équilibrée (validation) "
                f"{info['validation']:.3f} · {grille[-1]['secondes']:.0f} s"
            )
            score = (info["validation"], -info["perte_validation"])
            if best is None or score > best[1]:
                best = (net, score)
    net = best[0]

    test = mesures(net.predire(donnees.graphe, x[:, i_test]), y[:, i_test], m[:, i_test])
    # vitesse : un scénario à la fois, comme `simulate`
    t0 = time.perf_counter()
    for s in i_test:
        net.predire(donnees.graphe, x[:, [s]])
    ms_gnn = 1000 * (time.perf_counter() - t0) / len(i_test)
    # le Monte-Carlo sur les mêmes scénarios, avec le nombre de tirages de `simulate`
    _, ms_mc = etiquettes(nodes, deps, donnees, [pannes[s] for s in i_test], r.n_tirages, 0)
    test.update({"ms_gnn": ms_gnn, "ms_monte_carlo": ms_mc, "n_scenarios": int(len(i_test))})
    meta = {
        "ids": donnees.ids,
        "types": donnees.types,
        "etat": OperatingState.NORMAL.value,
        "data_version": data_version,
        "entraine_le": datetime.now(UTC).isoformat(timespec="seconds"),
        "scenarios": {"n1": n1, "n2": len(pannes) - n1, "n_tirages": tirages},
        "grille": grille,
        "test": test,
        "reglages": {k: v for k, v in r.__dict__.items()},
        "sources": SOURCES,
    }
    return Resultat(net, meta)
