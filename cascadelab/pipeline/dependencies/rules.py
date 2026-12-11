"""Application des règles de `config/dependency_rules.yaml` aux sites d'une ville.

Formules (détail et sources dans `docs/liens-automatiques.md`) :

- distance d(i, j) : haversine, `cascadelab.core.geo.distance_m` ; ou, pour
                    `distance_route`, plus court chemin par les routes (Dijkstra,
                    `cascadelab.core.routes`) ;
- candidats   S(j) = { i : d(i, j) ≤ D_max }, triés par distance croissante ;
- liens       j est relié à ses k premiers candidats (k = `n_links`, « all » = tous) ;
- redondance  les liens d'une même cible et d'une même règle forment un groupe,
              la cible tombe quand moins de θ = `min_sources` sources du groupe marchent ;
- repli       règle avec `repli: true` : si S(j) est vide, j est relié à la source la
              plus proche, sans seuil (Mühlhofer et al. 2023, sous la Table C.3 :
              « target elements are linked to the closest element of the respective
              source type, irrespective of its distance »). Le lien est marqué `repli`.

Seules des méthodes publiées sont utilisées : chaque élément est sourcé dans
`docs/liens-automatiques.md`. Aucun score de confiance n'est calculé tant qu'une
méthode publiée n'a pas été retenue : chaque lien garde son origine (`estimated`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from cascadelab.core.geo import distance_m
from cascadelab.core.model import (
    Dependency,
    DependencyEffect,
    DependencyType,
    Node,
    OperatingState,
)
from cascadelab.core.routes import RoadGraph

ALL = "all"
REFERENCES = {
    "distance": "Mühlhofer et al. 2023, Table 1",
    "distance_route": "Mühlhofer et al. 2023, Table 1 et annexe C.1.3 (Dijkstra)",
}
REFERENCE_REPLI = "Mühlhofer et al. 2023, Table C.3 (sans seuil : la source la plus proche)"


def _metres(d: float) -> str:
    return f"{int(d):,}".replace(",", "\u202f") + " m"


def describe(rule: dict[str, Any]) -> str:
    """La règle en clair, ex. « la source la plus proche à moins de 3 000 m »."""
    d_max = rule.get("max_distance_m")
    route = " par la route" if rule.get("link_condition") == "distance_route" else ""
    within = ""
    if d_max is not None:
        within = " à moins de " + _metres(float(d_max))
    k = rule.get("n_links", 1)
    if k == ALL:
        what = f"toutes les sources{within}{route}"
    elif k == 1:
        what = f"la source la plus proche{within}{route} (zone de Voronoï)"
    else:
        what = f"les {k} sources les plus proches{within}{route}"
    theta = int(rule.get("min_sources", 1))
    if k != 1:
        what += (
            ", en panne seulement si elles tombent toutes"
            if theta == 1
            else f", en panne si moins de {theta} restent en marche"
        )
    return what


LINK_CONDITIONS = ("distance", "distance_route")


@dataclass(frozen=True)
class EstimatedLink:
    """Un lien estimé et les grandeurs qui l'expliquent (affichées sur la carte)."""

    dependency: Dependency
    distance_m: float
    rank: int  # 1 = source la plus proche de la cible
    method: str = ""  # la règle en clair, affichée sur la carte
    reference: str = ""  # publication d'où vient la méthode
    repli: bool = False  # aucune source sous le seuil : la plus proche, sans seuil


@dataclass(frozen=True)
class RuleReport:
    rule: str
    links: int
    targets: int  # cibles candidates (bon type de site)
    unlinked: tuple[str, ...]  # cibles sans source dans le rayon
    skipped: str | None = None  # raison si la règle n'a pas tourné
    repli: tuple[str, ...] = ()  # cibles reliées par le repli, au-delà du seuil


def _matches(node: Node, selector: dict[str, Any]) -> bool:
    if node.layer.value != selector["layer"]:
        return False
    kinds = selector.get("kind")
    if kinds is not None and node.kind not in _as_list(kinds):
        return False
    # attrs : valeurs d'attributs exigées, ex. {tension: "> 36 kV"} (postes du jeu OFEN) ;
    # attrs_not : valeurs exclues, ex. les postes qui ne sont pas dans le jeu OFEN
    return all(
        node.attrs.get(key) in _as_list(want) for key, want in selector.get("attrs", {}).items()
    ) and not any(
        node.attrs.get(key) in _as_list(no) for key, no in selector.get("attrs_not", {}).items()
    )


def _as_list(v: Any) -> list[Any]:
    return v if isinstance(v, list) else [v]


def _describe_selector(sel: dict[str, Any]) -> str:
    text = f"{sel['layer']} ({', '.join(map(str, _as_list(sel.get('kind') or [])))})"
    for key, want in sel.get("attrs", {}).items():
        text += f", {key} = {' ou '.join(map(str, _as_list(want)))}"
    for key, no in sel.get("attrs_not", {}).items():
        text += f", {key} ≠ {' ni '.join(map(str, _as_list(no)))}"
    return text


def check_rule(rule: dict[str, Any]) -> None:
    """Refuse une règle mal écrite, avec un message qui nomme la règle."""
    rid = rule.get("id", "?")
    cond = rule.get("link_condition", "distance")
    if cond not in LINK_CONDITIONS:
        raise ValueError(f"Règle {rid} : link_condition doit valoir {LINK_CONDITIONS}.")
    k = rule.get("n_links", 1)
    d_max = rule.get("max_distance_m")
    # Sans seuil publié, `max_distance_m: null` : pas de limite de distance. Seulement
    # pour un nombre fixe de sources (« toutes les sources » sans limite n'a pas de sens).
    if d_max is None and k == ALL:
        raise ValueError(f"Règle {rid} : n_links « all » demande un max_distance_m.")
    if d_max is not None and not float(d_max) > 0:
        raise ValueError(f"Règle {rid} : max_distance_m doit être positif.")
    if k != ALL and not (isinstance(k, int) and k >= 1):
        raise ValueError(f"Règle {rid} : n_links doit être un entier ≥ 1 ou « all ».")
    if rule.get("repli") and (d_max is None or cond == "distance_route"):
        # par la route, le Dijkstra s'arrête à D_max : pas de source plus loin à proposer
        raise ValueError(f"Règle {rid} : repli seulement avec un seuil et link_condition distance.")
    theta = rule.get("min_sources", 1)
    if not (isinstance(theta, int) and theta >= 1) or (k != ALL and theta > k):
        raise ValueError(f"Règle {rid} : min_sources doit être entre 1 et n_links.")


def _road_distances(
    targets: list[Node], sources: list[Node], roads: RoadGraph, d_max: float
) -> dict[str, list[tuple[float, str]]]:
    """Distance par la route de chaque cible à chaque source joignable en moins de D_max.

    Chaque site est rattaché au nœud routier le plus proche ; un Dijkstra part de
    chaque source (elles sont moins nombreuses que les cibles), arrêté à D_max.
    """
    snap_t = roads.nearest([(t.lon, t.lat) for t in targets])
    snap_s = roads.nearest([(s.lon, s.lat) for s in sources])
    out: dict[str, list[tuple[float, str]]] = {t.id: [] for t in targets}
    for s, (s_node, _) in zip(sources, snap_s, strict=True):
        lengths = roads.lengths_from(s_node, d_max)
        for t, (t_node, _) in zip(targets, snap_t, strict=True):
            if t_node in lengths and s.id != t.id:
                out[t.id].append((lengths[t_node], s.id))
    return out


def apply_rule(
    rule: dict[str, Any], nodes: list[Node], roads: RoadGraph | None = None
) -> tuple[list[EstimatedLink], RuleReport]:
    """Liens d'une règle. Déterministe : mêmes sites, mêmes liens.

    `roads` : réseau routier, nécessaire aux règles `link_condition: distance_route`.
    """
    check_rule(rule)
    rid = rule["id"]
    # Les sites de la marge de recherche (`hors_zone`) ne servent que de sources :
    # leurs propres sources ne sont pas cherchées, leurs liens seraient faux.
    targets = [n for n in nodes if _matches(n, rule["target"]) and not n.attrs.get("hors_zone")]
    sources = [n for n in nodes if _matches(n, rule["source"])]

    by_road = rule.get("link_condition", "distance") == "distance_route"
    if by_road and not roads:
        reason = "routes absentes : relancer `cascadelab fetch` pour les télécharger"
        return [], RuleReport(rid, 0, len(targets), (), skipped=reason)

    for found, sel in ((targets, rule["target"]), (sources, rule["source"])):
        if not found:
            reason = f"aucun site {_describe_selector(sel)} dans les données"
            return [], RuleReport(rid, 0, len(targets), (), skipped=reason)

    d_max = math.inf if rule.get("max_distance_m") is None else float(rule["max_distance_m"])
    k = rule.get("n_links", 1)
    theta = int(rule.get("min_sources", 1))
    method = describe(rule)
    ref = REFERENCES[rule.get("link_condition", "distance")]

    on_road = _road_distances(targets, sources, roads, d_max) if by_road and roads else {}
    links: list[EstimatedLink] = []
    unlinked: list[str] = []
    repli: list[str] = []
    for t in targets:
        # toutes les sources, triées par distance (égalités départagées par l'id)
        if by_road:
            ranked = sorted(on_road[t.id])
        else:
            ranked = sorted(
                (distance_m(s.lon, s.lat, t.lon, t.lat), s.id) for s in sources if s.id != t.id
            )
        chosen = [(d, sid) for d, sid in ranked if d <= d_max]
        fallback = not chosen and bool(rule.get("repli")) and bool(ranked)
        if fallback:
            chosen = ranked[:1]  # la source la plus proche, quelle que soit sa distance
            repli.append(t.id)
        elif not chosen:
            unlinked.append(t.id)
            continue
        elif k != ALL:
            chosen = chosen[:k]
        group = f"{rid}:{t.id}"
        for rank, (d, sid) in enumerate(chosen, start=1):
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
                group=group,
                min_sources=1 if fallback else theta,
            )
            if fallback:
                how = f"repli · au-delà de {_metres(d_max)} : la source la plus proche, sans seuil"
                links.append(EstimatedLink(dep, round(d, 1), rank, how, REFERENCE_REPLI, True))
            else:
                links.append(EstimatedLink(dep, round(d, 1), rank, method, ref))

    report = RuleReport(rid, len(links), len(targets), tuple(unlinked), repli=tuple(repli))
    return links, report


def estimate_dependencies(
    nodes: list[Node], rules: list[dict[str, Any]], roads: RoadGraph | None = None
) -> tuple[list[EstimatedLink], list[RuleReport]]:
    """Applique toutes les règles actives (`enabled` absent ou vrai)."""
    links: list[EstimatedLink] = []
    reports: list[RuleReport] = []
    for rule in rules:
        if rule.get("enabled", True) is False:
            continue
        rule_links, report = apply_rule(rule, nodes, roads)
        links.extend(rule_links)
        reports.append(report)
    return links, reports
