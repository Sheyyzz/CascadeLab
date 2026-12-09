"""Commande unique `cascadelab` : pilote tout le projet sans manipulation manuelle.

    cascadelab villes                        liste les villes configurées
    cascadelab config --city geneve          affiche la configuration d'une ville
    cascadelab fetch --city lausanne         sources → nettoyage → nodes.geojson
    cascadelab build --city lausanne         sources → nettoyage → dépendances → graphe
    cascadelab simulate scenarios/x.yaml     lance un scénario (Monte-Carlo ou GNN)

Les commandes marquées « à venir » seront remplies au fil des étapes du plan.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
import yaml

from cascadelab.core.config import available_cities, load_city

CityOpt = Annotated[str | None, typer.Option(help="Nom de la ville (cities/<nom>.yaml).")]

app = typer.Typer(help="CascadeLab : jumeau numérique et cascades entre infrastructures.")


def _a_venir(etape: str) -> None:
    typer.echo(f"Pas encore implémenté ({etape}).", err=True)
    raise typer.Exit(code=2)


@app.command()
def villes() -> None:
    """Liste les villes disponibles (fichiers cities/*.yaml)."""
    for name in available_cities():
        typer.echo(name)


@app.command()
def config(city: CityOpt = None) -> None:
    """Affiche la configuration complète d'une ville."""
    typer.echo(yaml.safe_dump(load_city(city), allow_unicode=True, sort_keys=False))


ZoneOpt = Annotated[str, typer.Option(help="demo (quartier de démo) ou ville (ville entière).")]


@app.command()
def fetch(
    city: CityOpt = None,
    zone: ZoneOpt = "demo",
    offline: Annotated[
        bool, typer.Option(help="Relire les données déjà téléchargées sans réseau.")
    ] = False,
) -> None:
    """Télécharge et nettoie les sites d'une ville (couches actives de sa config)."""
    import logging
    import urllib.error

    from cascadelab.pipeline.run import fetch_city

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    try:
        report = fetch_city(load_city(city), zone, offline=offline)
    except urllib.error.URLError as e:
        typer.echo(f"Source injoignable ({e.reason}). Réessayer plus tard.", err=True)
        raise typer.Exit(code=1) from e
    except FileNotFoundError as e:
        typer.echo(f"Données brutes absentes : {e.filename}. Lancer sans --offline.", err=True)
        raise typer.Exit(code=1) from e
    typer.echo(f"{report.city} · {report.zone.name} : {len(report.nodes)} sites")
    for (layer, kind), n in sorted(report.counts.items()):
        typer.echo(f"  {layer:<14} {kind:<18} {n}")
    for w in report.warnings:
        typer.echo(f"Attention : {w}", err=True)
    typer.echo(f"Écrit : {report.output}")


@app.command()
def build(city: CityOpt = None) -> None:
    """Construit le graphe d'une ville de bout en bout."""
    load_city(city)
    _a_venir("étape 1 : pipeline de données et graphe")


@app.command()
def simulate(
    scenario: Annotated[Path, typer.Argument(exists=True, help="Fichier scenarios/*.yaml.")],
    model: Annotated[str, typer.Option(help="monte_carlo ou gnn.")] = "monte_carlo",
) -> None:
    """Lance un scénario de cascade."""
    _a_venir("étape 1 : moteur de propagation simple")


if __name__ == "__main__":
    app()
