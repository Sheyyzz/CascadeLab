"""Lancer un scénario de bout en bout : moteur, run rejouable, résumé pour la carte.

Utilisé par `cascadelab simulate` et par le bouton « Lancer » de la carte
(`cascadelab map`, onglet Scénario). Les deux écrivent les mêmes fichiers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cascadelab.core.config import load_impact_conf, load_repair_conf
from cascadelab.core.geo import resolve_zone
from cascadelab.engine.monte_carlo import MonteCarloModel
from cascadelab.engine.patients import patients_affected
from cascadelab.engine.personnes import people_affected
from cascadelab.engine.reparation import load_repair_defaults
from cascadelab.engine.runs import map_summary, save_run, write_map_summary
from cascadelab.engine.scenario import scenario_from_dict
from cascadelab.pipeline.run import city_slug, data_dir


@dataclass
class Lancement:
    scenario: Any
    impact: Any
    people: dict[str, float]
    hectares: set[str]
    patients: dict[str, Any] | None
    record: Any
    run_file: Path


def run_scenario(
    raw: dict[str, Any],
    conf: dict,
    zone: str,
    graph: Any,
    runs: int | None = None,
    seed: int | None = None,
    model: str = "monte_carlo",
    exclure: list[str] | None = None,
) -> Lancement:
    """Simule `raw` sur `graph` et écrit le run (data/runs/) et simulation.json.

    `model` : monte_carlo, ou gnn (réseau entraîné par `cascadelab gnn entrainer`).
    Lève ValueError si le scénario est invalide (sélecteur sans site, etc.),
    FileNotFoundError si le GNN n'est pas encore entraîné.
    `exclure` : couches masquées sur la carte à laisser hors du calcul (voir `exclus`).
    """
    repair = load_repair_defaults(load_repair_conf(), str(conf.get("country", "")))
    retires = exclus(graph.nodes, exclure or [])
    sans_liens = "liens" in (exclure or [])
    deps = [
        d
        for d in graph.dependencies
        if not sans_liens and d.source not in retires and d.target not in retires
    ]
    sc = scenario_from_dict(raw, graph.nodes, deps, {"n_runs": runs, "seed": seed}, repair)
    origine = [f.node_id for f in sc.failures if f.node_id in retires]
    if origine:
        raise ValueError(
            "Site d'origine dans une couche masquée : l'afficher, ou décocher "
            "« Ignorer les couches masquées »."
        )
    folder = data_dir() / "processed" / city_slug(conf) / resolve_zone(conf, zone).slug
    if model == "gnn":
        from cascadelab.ai.gnn.modele import GnnModel, chemin_modele

        try:
            moteur = GnnModel(graph.nodes, deps, chemin_modele(folder), graph.version)
        except FileNotFoundError as e:
            raise ValueError(
                "GNN pas encore entraîné pour cette zone : lancer « cascadelab gnn entrainer »."
            ) from e
    elif model == "monte_carlo":
        moteur = MonteCarloModel(graph.nodes, deps, load_impact_conf())
    else:
        raise ValueError(f"Modèle inconnu : {model!r} (monte_carlo ou gnn).")
    impact = moteur.simulate(sc)
    if retires:
        # un événement local touche aussi les sites masqués : on les retire du résultat
        for champ in (
            "failure_probability",
            "confidence_95",
            "time_to_failure_min",
            "failure_mode",
            "restored_at_min",
            "restored_share",
        ):
            vals = getattr(impact, champ)
            setattr(impact, champ, {i: v for i, v in vals.items() if i not in retires})
        impact.out_of_service_at_start = [
            i for i in impact.out_of_service_at_start if i not in retires
        ]
    people = people_affected(graph.nodes, impact.failure_probability)
    impact.people_affected = people["max"]
    record, out = save_run(
        data_dir() / "runs",
        {**raw, **({"n_runs": runs} if runs else {}), **({"exclure": exclure} if exclure else {})},
        impact,
        city_slug(conf),
        graph.version,
    )
    hectares = {n.id for n in graph.nodes if n.layer.value == "population"}
    summary = map_summary(record, sc, impact, deps)
    if exclure:
        summary["exclus"] = {"couches": sorted(exclure), "sites": len(retires)}
    if hectares:
        summary["people_affected"] = people
    patients = patients_affected(graph.nodes, impact.failure_probability)
    if patients is not None:
        summary["patients"] = patients
    write_map_summary(folder, summary)
    # briefing sans IA, tout de suite (le LLM le réécrit à la demande : cascadelab briefing)
    from cascadelab.ai.briefing import ecrire, rediger

    ecrire(folder, rediger(folder))
    return Lancement(sc, impact, people, hectares, patients, record, out)


def exclus(nodes: Any, cles: list[str]) -> set[str]:
    """Sites des couches masquées sur la carte (mêmes clés que le panneau Couches).

    Clés : un type de site (`substation`, `hospital`…) pour les sites de la zone,
    `hors_zone` pour ceux cherchés autour, `population` pour les hectares.
    `liens` (tous les liens) est traité à part dans `run_scenario`.
    """
    cles_set = set(cles)
    out = set()
    for n in nodes:
        if n.layer.value == "population":
            cle = "population"
        elif n.attrs.get("hors_zone"):
            cle = "hors_zone"
        else:
            cle = n.kind
        if cle in cles_set:
            out.add(n.id)
    return out


def exclure_from_map(body: Any) -> list[str]:
    """Couches masquées envoyées par la carte quand l'option est cochée (sinon [])."""
    cles = body.get("exclure") if isinstance(body, dict) else None
    if cles is None:
        return []
    if not isinstance(cles, list) or not all(isinstance(c, str) for c in cles):
        raise ValueError("« exclure » doit être une liste de couches.")
    return cles


# Champs acceptés depuis la carte (le reste est ignoré : ville et zone sont celles
# servies par `cascadelab map`).
MAP_KEYS = ("name", "state", "failures", "events", "n_runs", "horizon_min", "seed")
MODELES = ("monte_carlo", "gnn")
MAX_RUNS = 10_000


def scenario_from_map(body: Any) -> dict[str, Any]:
    """Scénario envoyé par l'onglet Scénario de la carte, vérifié avant le moteur."""
    if not isinstance(body, dict):
        raise ValueError("Le scénario doit être un objet JSON.")
    raw = {k: body[k] for k in MAP_KEYS if k in body}
    if not raw.get("failures") and not raw.get("events"):
        raise ValueError("Choisir au moins un site d'origine ou un événement.")
    # le nom sert dans le nom du fichier du run : lettres, chiffres, tirets
    raw["name"] = re.sub(r"[^\w-]+", "-", str(raw.get("name") or "scenario-carte"))[:60]
    n = int(raw.get("n_runs", 1000))
    if not 1 <= n <= MAX_RUNS:
        raise ValueError(f"Nombre de tirages entre 1 et {MAX_RUNS}.")
    raw["n_runs"] = n
    return raw


def model_from_map(body: Any) -> str:
    """Moteur choisi dans l'onglet Scénario (Monte-Carlo par défaut)."""
    model = str(body.get("model") or "monte_carlo") if isinstance(body, dict) else "monte_carlo"
    if model not in MODELES:
        raise ValueError(f"Modèle inconnu : {model!r} (monte_carlo ou gnn).")
    return model
