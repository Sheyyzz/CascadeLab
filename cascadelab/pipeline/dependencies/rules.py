"""Application des règles de `config/dependency_rules.yaml` aux sites d'une ville.

Formules (détail et sources dans `docs/liens-automatiques.md`) :

- distance d(i, j) : haversine, `cascadelab.core.geo.distance_m` ;
- candidats   S(j) = { i : d(i, j) ≤ D_max }, triés par distance croissante ;
- liens       j est relié à ses k premiers candidats (k = `n_links`, « all » = tous) ;
- redondance  les liens d'une même cible et d'une même règle forment un groupe,
              la cible tombe quand moins de θ = `min_sources` sources du groupe marchent ;
- confiance   k plus proches : c = c_max · max(0, 1 − d_k / d*_{k+1})
              tous dans le rayon : c_i = c_max · (1 − d_i / D_max)
              où d*_{k+1} = min(d_{k+1}, r_bord) : la source suivante la plus proche,
              ou le bord de la zone si une source inconnue peut s'y cacher.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from cascadelab.core.geo import Zone, distance_m
from cascadelab.core.model import (
    Dependency,
    DependencyEffect,
    DependencyType,
    Node,
    OperatingState,
)

ALL = "all"
LINK_CONDITIONS = ("distance", "distance_route")


@dataclass(frozen=True)
class EstimatedLink:
    """Un lien estimé et les grandeurs qui l'expliquent (affichées sur la carte)."""

    dependency: Dependency
    distance_m: float
    rank: int  # 1 = source la plus proche de la cible
    near_edge: bool  # une source hors de la zone pourrait être plus proche


@dataclass(frozen=True)
class RuleReport:
    rule: str
    links: int
    targets: int  # cibles candidates (bon type de site)
    unlinked: tuple[str, ...]  # cibles sans source dans le rayon
    skipped: str | None = None  # raison si la règle n'a pas tourné


def _matches(node: Node, selector: dict[str, Any]) -> bool:
    if node.layer.value != selector["layer"]:
        return False
    kinds = selector.get("kind")
    if kinds is None:
        return True
    return node.kind in ([kinds] if isinstance(kinds, str) else kinds)


def check_rule(rule: dict[str, Any]) -> None:
    """Refuse une règle mal écrite, avec un message qui nomme la règle."""
    rid = rule.get("id", "?")
    cond = rule.get("link_condition", "distance")
    if cond not in LINK_CONDITIONS:
        raise ValueError(f"Règle {rid} : link_condition doit valoir {LINK_CONDITIONS}.")
    if not float(rule.get("max_distance_m", 0)) > 0:
        raise ValueError(f"Règle {rid} : max_distance_m doit être positif.")
    k = rule.get("n_links", 1)
    if k != ALL and not (isinstance(k, int) and k >= 1):
        raise ValueError(f"Règle {rid} : n_links doit être un entier ≥ 1 ou « all ».")
    theta = rule.get("min_sources", 1)
    if not (isinstance(theta, int) and theta >= 1) or (k != ALL and theta > k):
        raise ValueError(f"Règle {rid} : min_sources doit être entre 1 et n_links.")
    if not 0 <= float(rule.get("confidence_max", 0.5)) <= 1:
        raise ValueError(f"Règle {rid} : confidence_max doit être entre 0 et 1.")


def distance_to_edge(zone: Zone | None, node: Node) -> float:
    """r_bord : distance du site au bord de la zone (infinie hors d'un cercle)."""
    if zone is None or not zone.is_circle:
        return math.inf
    assert zone.lon is not None and zone.lat is not None and zone.radius_m is not None
    return max(0.0, zone.radius_m - distance_m(zone.lon, zone.lat, node.lon, node.lat))


def knn_confidence(c_max: float, d_k: float, d_next: float) -> float:
    """c = c_max · max(0, 1 − d_k / d_next) : marge entre la k-ième source et la suivante."""
    if math.isinf(d_next):
        return c_max
    if d_next <= 0:
        return 0.0
    return c_max * max(0.0, 1.0 - d_k / d_next)


def apply_rule(
    rule: dict[str, Any], nodes: list[Node], zone: Zone | None = None
) -> tuple[list[EstimatedLink], RuleReport]:
    """Liens d'une règle. Déterministe : mêmes sites, mêmes liens."""
    check_rule(rule)
    rid = rule["id"]
    targets = [n for n in nodes if _matches(n, rule["target"])]
    sources = [n for n in nodes if _matches(n, rule["source"])]

    if rule.get("link_condition", "distance") == "distance_route":
        reason = "distance par la route pas encore disponible (couche transports, étape 2)"
        return [], RuleReport(rid, 0, len(targets), (), skipped=reason)

    for found, sel in ((targets, rule["target"]), (sources, rule["source"])):
        if not found:
            kinds = sel.get("kind") or []
            kinds = ", ".join([kinds] if isinstance(kinds, str) else kinds)
            reason = f"aucun site {sel['layer']} ({kinds}) dans les données"
            return [], RuleReport(rid, 0, len(targets), (), skipped=reason)

    d_max = float(rule["max_distance_m"])
    k = rule.get("n_links", 1)
    theta = int(rule.get("min_sources", 1))
    c_max = float(rule.get("confidence_max", 0.5))

    links: list[EstimatedLink] = []
    unlinked: list[str] = []
    for t in targets:
        # toutes les sources, triées par distance (égalités départagées par l'id)
        ranked = sorted(
            ((distance_m(s.lon, s.lat, t.lon, t.lat), s.id) for s in sources if s.id != t.id),
        )
        within = [(d, sid) for d, sid in ranked if d <= d_max]
        if not within:
            unlinked.append(t.id)
            continue
        r_edge = distance_to_edge(zone, t)
        if k == ALL:
            chosen = within
            near_edge = r_edge < d_max
            confs = [c_max * (1.0 - d / d_max) for d, _ in chosen]
        else:
            chosen = within[:k]
            d_k = chosen[-1][0]
            d_next = ranked[len(chosen)][0] if len(ranked) > len(chosen) else math.inf
            near_edge = r_edge < d_k
            c = knn_confidence(c_max, d_k, min(d_next, r_edge))
            confs = [c] * len(chosen)
        group = f"{rid}:{t.id}"
        for rank, ((d, sid), c) in enumerate(zip(chosen, confs, strict=True), start=1):
            dep = Dependency(
                source=sid,
                target=t.id,
                type=DependencyType(rule["type"]),
                effect=DependencyEffect(rule.get("effect", "panne")),
                probability=float(rule.get("probability", 1.0)),
                delay_min=float(rule.get("delay_min", 0.0)),
                states=tuple(OperatingState(s) for s in rule.get("states", ["normal"])),
                rule=rid,
                estimated=True,
                confidence=round(c, 3),
                group=group,
                # θ ne peut pas dépasser le nombre de sources trouvées
                min_sources=min(theta, len(chosen)),
            )
            links.append(EstimatedLink(dep, round(d, 1), rank, near_edge))

    return links, RuleReport(rid, len(links), len(targets), tuple(unlinked))


def estimate_dependencies(
    nodes: list[Node], rules: list[dict[str, Any]], zone: Zone | None = None
) -> tuple[list[EstimatedLink], list[RuleReport]]:
    """Applique toutes les règles actives (`enabled` absent ou vrai)."""
    links: list[EstimatedLink] = []
    reports: list[RuleReport] = []
    for rule in rules:
        if rule.get("enabled", True) is False:
            continue
        rule_links, report = apply_rule(rule, nodes, zone)
        links.extend(rule_links)
        reports.append(report)
    return links, reports
