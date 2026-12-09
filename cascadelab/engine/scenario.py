"""Chargement des scénarios YAML (`scenarios/*.yaml`).

Les sites sont désignés par **sélecteur**, jamais par identifiant écrit à la
main, pour qu'un même scénario marche dans toutes les villes :

    failures:
      - select: {layer: energie, kind: substation, pick: most_connected}
        at_min: 0

Champs d'un sélecteur :
- `layer`, `kind` (une valeur ou une liste) : filtre les sites ;
- `pick` : `most_connected` (le site dont dépendent le plus d'autres sites : degré
  sortant le plus élevé, centralité de degré de Freeman 1978),
  `all` (tous) ou `first` (le premier par identifiant) ;
- `id` : un identifiant précis, réservé au bridge du cyber range et aux tests.

Durée d'une panne (`duration_min`, minutes avant la remise en service) :
- donnée dans le scénario : valeur du scénario, `null` = inconnue ;
- sinon, durée publiée par défaut pour la couche du site (config/reparation.yaml,
  ex. CAIDI de l'ElCom pour l'électricité) ;
- sinon inconnue : le site reste en panne jusqu'à l'horizon.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import yaml

from cascadelab.core.model import (
    Dependency,
    DependencyEffect,
    Failure,
    Layer,
    LocalEvent,
    Node,
    OperatingState,
    Scenario,
)
from cascadelab.engine.reparation import RepairDefault, default_duration

PICKS = ("most_connected", "all", "first")


def _as_set(value: Any) -> set[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return {value}
    return {str(v) for v in value}


def select_nodes(
    selector: Mapping[str, Any],
    nodes: Iterable[Node],
    deps: Iterable[Dependency],
    state: OperatingState = OperatingState.NORMAL,
) -> list[Node]:
    nodes = list(nodes)
    if "id" in selector:
        found = [n for n in nodes if n.id == str(selector["id"])]
        if not found:
            raise ValueError(f"Aucun site avec l'identifiant {selector['id']!r}.")
        return found
    layers, kinds = _as_set(selector.get("layer")), _as_set(selector.get("kind"))
    candidates = sorted(
        (
            n
            for n in nodes
            if (layers is None or n.layer.value in layers) and (kinds is None or n.kind in kinds)
        ),
        key=lambda n: n.id,
    )
    if not candidates:
        raise ValueError(f"Aucun site ne correspond au sélecteur {dict(selector)}.")
    pick = selector.get("pick", "most_connected")
    if pick not in PICKS:
        raise ValueError(f"pick inconnu : {pick!r} (attendu : {', '.join(PICKS)})")
    if pick == "all":
        return candidates
    if pick == "first":
        return candidates[:1]
    # most_connected : le plus de liens sortants « panne » actifs dans l'état simulé
    out_degree = Counter(
        d.source for d in deps if d.effect is DependencyEffect.PANNE and state in d.states
    )
    return [max(candidates, key=lambda n: (out_degree[n.id], -candidates.index(n)))]


def scenario_from_dict(
    raw: Mapping[str, Any],
    nodes: Iterable[Node],
    deps: Iterable[Dependency],
    overrides: Mapping[str, Any] | None = None,
    repair_defaults: list[RepairDefault] | None = None,
) -> Scenario:
    """Résout les sélecteurs d'un scénario sur un graphe donné."""
    nodes, deps = list(nodes), list(deps)
    raw = {**raw, **{k: v for k, v in (overrides or {}).items() if v is not None}}
    state = OperatingState(raw.get("state", "normal"))

    failures: list[Failure] = []
    for f in raw.get("failures") or []:
        sel = f.get("select") or ({"id": f["node"]} if "node" in f else None)
        if sel is None:
            raise ValueError("Chaque panne a besoin de `select` (ou `node`).")
        for n in select_nodes(sel, nodes, deps, state):
            if "duration_min" in f:
                d = f["duration_min"]
                duration = None if d is None else float(d)
                origin = "scénario"
            else:
                rd = default_duration(n.layer.value, repair_defaults or [])
                duration = rd.duration_min if rd else None
                origin = rd.label() if rd else None
            failures.append(
                Failure(
                    n.id,
                    at_min=float(f.get("at_min", 0)),
                    cause=str(f.get("cause", "panne")),
                    duration_min=duration,
                    duration_source=origin,
                )
            )

    events: list[LocalEvent] = []
    for e in raw.get("events") or []:
        centre = e.get("center") or {}
        if "select" in centre:
            n = select_nodes(centre["select"], nodes, deps, state)[0]
            lon, lat = n.lon, n.lat
        else:
            lon, lat = float(centre["lon"]), float(centre["lat"])
        layers = e.get("layers")
        events.append(
            LocalEvent(
                kind=str(e["kind"]),
                lon=lon,
                lat=lat,
                radius_m=float(e["radius_m"]),
                at_min=float(e.get("at_min", 0)),
                probability=float(e.get("probability", 1.0)),
                layers=tuple(Layer(x) for x in layers) if layers else None,
                duration_min=None if e.get("duration_min") is None else float(e["duration_min"]),
            )
        )

    return Scenario(
        name=str(raw["name"]),
        city=str(raw.get("city", "")),
        failures=tuple(failures),
        events=tuple(events),
        n_runs=int(raw.get("n_runs", 1000)),
        horizon_min=float(raw.get("horizon_min", 24 * 60)),
        seed=None if raw.get("seed") is None else int(raw["seed"]),
        state=state,
    )


def load_scenario_file(path: Path) -> dict[str, Any]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
