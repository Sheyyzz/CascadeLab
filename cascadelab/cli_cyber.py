"""Sous-commandes `cascadelab cyber …` : piloter le cyber range isolé (étape 4).

cascadelab cyber lab              démarre le lab (docker compose, réseaux internes)
cascadelab cyber lab --arret      l'arrête et efface ses volumes
cascadelab cyber etat             état des automates et des cibles
"""

from __future__ import annotations

import json
import subprocess
import time
from typing import Annotated

import typer

from cascadelab.bridge.cibles import LAB, charger_cibles
from cascadelab.core.config import ROOT

COMPOSE = ROOT / "cyber-range" / "docker-compose.yml"
SORTIES = ROOT / "cyber-range" / "sorties"

app = typer.Typer(help="Cyber range isolé : lab, attaque émulée, détection, pont vers le graphe.")


def compose(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["docker", "compose", "-f", str(COMPOSE), *args], check=check)
    except FileNotFoundError as e:
        typer.echo("Docker introuvable : installer Docker Desktop et le démarrer.", err=True)
        raise typer.Exit(code=1) from e
    except subprocess.CalledProcessError as e:
        raise typer.Exit(code=e.returncode) from e


@app.command()
def lab(
    arret: Annotated[bool, typer.Option(help="Arrête le lab et efface ses volumes.")] = False,
) -> None:
    """Démarre (ou arrête) le lab Docker isolé."""
    if arret:
        compose("down", "-v")
        return
    for d in ("etat", "journaux"):
        (SORTIES / d).mkdir(parents=True, exist_ok=True)
    compose("up", "-d")
    typer.echo("Lab démarré. État : cascadelab cyber etat")


@app.command()
def etat() -> None:
    """Affiche l'état des automates (sorties/etat) et les cibles du lab."""
    for f in sorted((SORTIES / "etat").glob("*.json")):
        e = json.loads(f.read_text(encoding="utf-8"))
        age = time.time() - e.pop("horodatage", 0)
        nom, role = e.pop("nom"), e.pop("role")
        details = ", ".join(f"{k} {v}" for k, v in e.items())
        vieux = f"  (pas de nouvelles depuis {age:.0f} s)" if age > 10 else ""
        typer.echo(f"{nom:<12} {role:<8} {details}{vieux}")
    typer.echo(f"\nCibles ({LAB.relative_to(ROOT)}) :")
    for c in charger_cibles():
        noeuds = (
            ", ".join(
                f"{g['select'].get('layer')}/{g['select'].get('kind')}" for g in c.graph_nodes
            )
            or "aucun nœud du graphe"
        )
        typer.echo(f"  {c.id:<26} {', '.join(c.hosts):<20} → {noeuds}")
