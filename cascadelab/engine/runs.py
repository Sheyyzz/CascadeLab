"""Résultats rejouables.

Chaque simulation enregistre son scénario, la version des données et la graine
aléatoire dans `data/runs/<run_id>/`. On peut ainsi comparer deux runs, refaire
une démo à l'identique, et les runs servent directement de jeu d'entraînement
au GNN.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from cascadelab.core.model import Impact


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    scenario: str
    city: str
    data_version: str  # empreinte des données d'entrée (hash du graphe exporté)
    seed: int
    model: str  # "monte_carlo" ou "gnn"
    code_version: str  # commit git


def code_version() -> str:
    """Commit git courant, ou « inconnu » hors d'un dépôt git."""
    import subprocess

    from cascadelab.core.config import ROOT

    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return out.stdout.strip() or "inconnu"
    except (OSError, subprocess.SubprocessError):
        return "inconnu"


def impact_to_dict(impact: Impact) -> dict[str, Any]:
    d = asdict(impact)
    d["failure_mode"] = {k: v.value for k, v in impact.failure_mode.items()}
    d["confidence_95"] = {k: list(v) for k, v in impact.confidence_95.items()}
    return d


def save_run(
    runs_dir: Path,
    scenario_raw: dict[str, Any],
    impact: Impact,
    city: str,
    data_version: str,
) -> tuple[RunRecord, Path]:
    """Écrit `run.json` (métadonnées), `scenario.yaml` et `impact.json` dans un dossier."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-{impact.scenario}-{impact.seed}"
    record = RunRecord(
        run_id=run_id,
        scenario=impact.scenario,
        city=city,
        data_version=data_version,
        seed=int(impact.seed or 0),
        model=impact.model,
        code_version=code_version(),
    )
    out = runs_dir / run_id
    out.mkdir(parents=True, exist_ok=False)
    # La graine réellement utilisée est écrite dans le scénario : le rejouer donne le même run.
    replay = {**scenario_raw, "seed": record.seed}
    (out / "scenario.yaml").write_text(
        yaml.safe_dump(replay, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    (out / "run.json").write_text(
        json.dumps(asdict(record), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (out / "impact.json").write_text(
        json.dumps(impact_to_dict(impact), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return record, out


MAP_FILE = "simulation.json"


def map_summary(
    record: RunRecord,
    scenario: Any,
    impact: Impact,
    dependencies: list[Any],
) -> dict[str, Any]:
    """Le dernier run, sous la forme lue par la carte (map/).

    `links` liste les liens qui ont transmis la panne : lien « panne » actif dans
    l'état simulé, dont la source et la cible sont tombées, la cible n'étant pas
    une panne de départ. Identifiants identiques à ceux de dependencies.geojson.
    """
    p = impact.failure_probability
    initial = {f.node_id for f in scenario.failures}
    sites = {
        i: {
            "p": p[i],
            "ci95": list(impact.confidence_95.get(i, (p[i], p[i]))),
            "t_min": impact.time_to_failure_min.get(i),
            "r_min": impact.restored_at_min.get(i),
            "r_share": impact.restored_share.get(i),
            "mode": impact.failure_mode[i].value if i in impact.failure_mode else None,
        }
        for i in p
        if p[i] > 0 or i in impact.out_of_service_at_start
    }
    links = [
        f"{d.rule}:{d.source}->{d.target}"
        for d in dependencies
        if d.effect.value == "panne"
        and scenario.state in d.states
        and p.get(d.source, 0) > 0
        and p.get(d.target, 0) > 0
        and d.target not in initial
    ]
    return {
        "run_id": record.run_id,
        "scenario": record.scenario,
        "data_version": record.data_version,
        "seed": record.seed,
        "model": impact.model,
        "runtime_ms": impact.runtime_ms,
        "n_runs": impact.n_runs,
        "horizon_min": scenario.horizon_min,
        "initial": sorted(initial),
        "durations": {
            f.node_id: {"min": f.duration_min, "source": f.duration_source, "cause": f.cause}
            for f in scenario.failures
        },
        "events": [
            {"kind": e.kind, "center": [e.lon, e.lat], "radius_m": e.radius_m}
            for e in scenario.events
        ],
        "out_of_service_at_start": list(impact.out_of_service_at_start),
        "sites": sites,
        "links": links,
    }


def write_map_summary(folder: Path, summary: dict[str, Any]) -> Path:
    out = folder / MAP_FILE
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return out
