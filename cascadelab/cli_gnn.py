"""Sous-commandes `cascadelab gnn …` : IA 1, le GNN rapide (étape 3, docs/gnn.md).

cascadelab gnn entrainer             entraîne le GNN sur les simulations du graphe de la ville
cascadelab gnn entrainer --fictif    essai sur une ville fictive, sans données
cascadelab gnn etat                  mesures du GNN entraîné (test, vitesse)
"""

from __future__ import annotations

import json
from typing import Annotated

import typer
import yaml

from cascadelab.core.config import CONFIG_DIR, load_city

app = typer.Typer(help="IA 1 · GNN : prédit les sites touchés en quelques millisecondes.")

CityOpt = Annotated[str | None, typer.Option(help="Nom de la ville (cities/<nom>.yaml).")]
ZoneOpt = Annotated[
    str | None, typer.Option(help="demo ou ville. Par défaut : la zone du dernier fetch.")
]


def _reglages(n_paires, couches, neurones, epoques):
    from cascadelab.ai.gnn.entrainement import Reglages

    path = CONFIG_DIR / "gnn.yaml"
    conf = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}
    r = Reglages.depuis(conf)
    if n_paires is not None:
        r.n_paires = n_paires
    if couches is not None:
        r.couches = [couches]
    if neurones is not None:
        r.neurones = [neurones]
    if epoques is not None:
        r.epoques = epoques
    return r


def _dossier(city, zone, fictif):
    from cascadelab.core.geo import resolve_zone
    from cascadelab.pipeline.run import active_zone, city_slug, data_dir

    if fictif:
        return data_dir() / "processed" / "_fictif"
    conf = load_city(city)
    zone = zone or active_zone(city_slug(conf))
    return data_dir() / "processed" / city_slug(conf) / resolve_zone(conf, zone).slug


def afficher(meta: dict) -> None:
    t = meta["test"]
    typer.echo(
        f"Test ({t['n_scenarios']} scénarios jamais vus) : exactitude équilibrée "
        f"{t['exactitude_equilibree']:.1%} · exactitude {t['exactitude']:.1%} · "
        f"erreur absolue moyenne {t['erreur_abs_moyenne']:.3f}"
    )
    typer.echo(
        f"Vitesse par scénario : GNN {t['ms_gnn']:.2f} ms · Monte-Carlo "
        f"{t['ms_monte_carlo']:.1f} ms ({meta['reglages']['n_tirages']} tirages) · "
        f"× {t['ms_monte_carlo'] / max(t['ms_gnn'], 1e-9):.0f}"
    )
    r = meta["reseau"]
    typer.echo(f"Réseau retenu : {r['couches']} couche(s) GINE × {r['neurones']} neurones")


@app.command()
def entrainer(
    city: CityOpt = None,
    zone: ZoneOpt = None,
    fictif: Annotated[
        bool, typer.Option(help="Ville fictive (essai sans données, rien de réel).")
    ] = False,
    paires: Annotated[
        int | None, typer.Option(help="Nombre de paires de pannes N-2 (défaut : config/gnn.yaml).")
    ] = None,
    couches: Annotated[
        int | None, typer.Option(help="Fixer le nombre de couches (sinon grille 1, 2, 3).")
    ] = None,
    neurones: Annotated[
        int | None, typer.Option(help="Fixer la largeur (sinon grille 8, 16, 32).")
    ] = None,
    epoques: Annotated[int | None, typer.Option(help="Nombre d'époques (défaut 50).")] = None,
) -> None:
    """Simule des pannes avec le Monte-Carlo, puis entraîne le GNN à les prédire."""
    from cascadelab.ai.gnn.entrainement import entrainer as lancer
    from cascadelab.ai.gnn.modele import chemin_modele

    reglages = _reglages(paires, couches, neurones, epoques)
    dossier = _dossier(city, zone, fictif)
    if fictif:
        from cascadelab.ai.gnn.fictif import ville_fictive

        nodes, deps = ville_fictive()
        version = "fictif"
        typer.echo("Ville fictive : sites et liens tirés au hasard, rien de réel.")
    else:
        from cascadelab.cli import _graph_or_exit, _zone

        conf = load_city(city)
        g = _graph_or_exit(conf, _zone(conf, zone))
        nodes, deps, version = g.nodes, g.dependencies, g.version
    typer.echo(f"Graphe : {len(nodes)} sites, {len(deps)} liens")
    try:
        res = lancer(nodes, deps, reglages, version, log=typer.echo)
    except ValueError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(code=1) from e
    chemin = chemin_modele(dossier)
    res.reseau.enregistrer(chemin, res.meta)
    afficher({**res.meta, "reseau": res.reseau.config})
    typer.echo(f"Écrit : {chemin.with_suffix('.npz')}")
    if not fictif:
        typer.echo("Essayer : cascadelab simulate scenarios/exemple-panne-poste.yaml --model gnn")


@app.command()
def etat(city: CityOpt = None, zone: ZoneOpt = None, fictif: bool = False) -> None:
    """Affiche les mesures du GNN entraîné pour la zone."""
    from cascadelab.ai.gnn.modele import chemin_modele

    chemin = chemin_modele(_dossier(city, zone, fictif)).with_suffix(".json")
    if not chemin.exists():
        typer.echo("Pas encore de GNN pour cette zone : cascadelab gnn entrainer", err=True)
        raise typer.Exit(code=1)
    meta = json.loads(chemin.read_text(encoding="utf-8"))
    typer.echo(f"Entraîné le {meta['entraine_le']} · données {meta['data_version']}")
    afficher(meta)
