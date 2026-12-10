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
    record: Any
    run_file: Path


def run_scenario(
    raw: dict[str, Any],
    conf: dict,
    zone: str,
    graph: Any,
    runs: int | None = None,
    seed: int | None = None,
) -> Lancement:
    """Simule `raw` sur `graph` et écrit le run (data/runs/) et simulation.json.

    Lève ValueError si le scénario est invalide (sélecteur sans site, etc.).
    """
    repair = load_repair_defaults(load_repair_conf(), str(conf.get("country", "")))
    sc = scenario_from_dict(
        raw, graph.nodes, graph.dependencies, {"n_runs": runs, "seed": seed}, repair
    )
    impact = MonteCarloModel(graph.nodes, graph.dependencies, load_impact_conf()).simulate(sc)
    people = people_affected(graph.nodes, impact.failure_probability)
    impact.people_affected = people["max"]
    record, out = save_run(
        data_dir() / "runs",
        {**raw, **({"n_runs": runs} if runs else {})},
        impact,
        city_slug(conf),
        graph.version,
    )
    hectares = {n.id for n in graph.nodes if n.layer.value == "population"}
    summary = map_summary(record, sc, impact, graph.dependencies)
    if hectares:
        summary["people_affected"] = people
    folder = data_dir() / "processed" / city_slug(conf) / resolve_zone(conf, zone).slug
    write_map_summary(folder, summary)
    # briefing sans IA, tout de suite (le LLM le réécrit à la demande : cascadelab briefing)
    from cascadelab.ai.briefing import ecrire, rediger

    ecrire(folder, rediger(folder))
    return Lancement(sc, impact, people, hectares, record, out)


# Champs acceptés depuis la carte (le reste est ignoré : ville et zone sont celles
# servies par `cascadelab map`).
MAP_KEYS = ("name", "state", "failures", "events", "n_runs", "horizon_min", "seed")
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
