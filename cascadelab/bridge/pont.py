"""Pont cyber range → graphe : cibles compromises → scénario → cascade.

Une cible du lab confirmée compromise (cascadelab/bridge/alertes.py) fait tomber
ses nœuds du graphe (`graph_nodes` de son target.yaml, mêmes sélecteurs que les
scénarios). Le scénario produit est un scénario ordinaire (cause
`attaque:<cible>`), simulé par le moteur et affiché sur la carte comme les autres.

Choix :
- toutes les pannes partent à t = 0 : les secondes qui séparent les étapes dans le
  lab ne disent rien des délais dans la ville ;
- pas de `duration_min` : durée publiée par défaut de la couche
  (config/reparation.yaml, CAIDI de l'ElCom pour l'électricité), sinon inconnue.
  Aucune durée publiée propre aux pannes d'origine cyber n'a été retenue.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from cascadelab.bridge.alertes import Alerte
from cascadelab.bridge.cibles import Cible
from cascadelab.core.model import Dependency, Node
from cascadelab.engine.scenario import select_nodes


def scenario_attaque(compromis: dict[str, list[Alerte]], cibles: list[Cible], ville: str) -> dict:
    failures = [
        {
            "select": {**g["select"], "pick": g.get("pick", "most_connected")},
            "at_min": 0,
            "cause": f"attaque:{c.id}",
        }
        for c in cibles
        if c.id in compromis
        for g in c.graph_nodes
        if g.get("effect", "failure") == "failure"
    ]
    return {
        "name": "cyber-attaque",
        "city": ville,
        "state": "normal",
        "failures": failures,
        "n_runs": 1000,
        "horizon_min": 1440,
        "seed": 42,
    }


def noeuds_de(cible: Cible, nodes: list[Node], deps: list[Dependency]) -> tuple[list[Node], str]:
    """Nœuds du graphe d'une cible, et un message si son sélecteur ne trouve rien."""
    trouves, manques = [], []
    for g in cible.graph_nodes:
        sel = {**g["select"], "pick": g.get("pick", "most_connected")}
        try:
            trouves += select_nodes(sel, nodes, deps)
        except ValueError:
            manques.append(f"{sel.get('layer')}/{sel.get('kind')}")
    msg = f"aucun site {', '.join(manques)} dans la zone" if manques else ""
    if not cible.graph_nodes:
        msg = "pas de nœud du graphe (emplacement non public)"
    return trouves, msg


def retirer_manquants(raw: dict, nodes: list[Node], deps: list[Dependency]) -> dict:
    """Retire du scénario les pannes dont le sélecteur ne trouve aucun site."""
    garder = []
    for f in raw["failures"]:
        try:
            select_nodes(f["select"], nodes, deps)
            garder.append(f)
        except ValueError:
            pass
    return {**raw, "failures": garder}


def lire_jsonl(chemin: Path) -> list[dict]:
    if not chemin.exists():
        return []
    return [json.loads(x) for x in chemin.read_text("utf-8").splitlines() if x.strip()]


def etat_cyber(
    cibles: list[Cible],
    alertes: list[Alerte],
    compromis: dict[str, list[Alerte]],
    nodes: list[Node],
    deps: list[Dependency],
    sorties: Path,
    scenario: str | None,
) -> dict[str, Any]:
    """Ce que lit l'onglet Cyber range de la carte (cyber.json)."""
    automates = [
        json.loads(f.read_text("utf-8")) for f in sorted((sorties / "etat").glob("*.json"))
    ]
    copilote = sorties / "copilote.json"
    lignes = []
    for c in cibles:
        noeuds, msg = noeuds_de(c, nodes, deps)
        preuves = compromis.get(c.id, [])
        lignes.append(
            {
                "id": c.id,
                "nom": c.nom,
                "description": c.description,
                "protocol": c.protocol,
                "machines": list(c.hosts),
                "compromise": bool(preuves),
                "depuis": preuves[0].horodatage if preuves else None,
                "preuve": preuves[0].signature if preuves else None,
                "preuve_source": preuves[0].source if preuves else None,
                "noeuds": [
                    {
                        "id": n.id,
                        "name": n.attrs.get("nom") or n.name,
                        "code": n.attrs.get("code"),
                        "kind": n.kind,
                        "layer": n.layer.value,
                    }
                    for n in noeuds
                ],
                "message": msg,
            }
        )
    return {
        "maj": time.time(),
        "scenario": scenario,
        "cibles": lignes,
        "alertes": [a.to_dict() for a in alertes[-200:]],
        "attaque": lire_jsonl(sorties / "attaque.jsonl"),
        "automates": automates,
        "copilote": json.loads(copilote.read_text("utf-8")) if copilote.exists() else None,
    }
