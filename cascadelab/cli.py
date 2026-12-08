"""Commande unique `cascadelab` : pilote tout le projet sans manipulation manuelle.

    cascadelab villes                        liste les villes configurées
    cascadelab config --city geneve          affiche la configuration d'une ville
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
