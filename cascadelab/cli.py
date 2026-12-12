"""Commande unique `cascadelab` : pilote tout le projet sans manipulation manuelle.

cascadelab villes                        liste les villes configurées
cascadelab config --city geneve          affiche la configuration d'une ville
cascadelab fetch --city lausanne         sources → nettoyage → nodes.geojson
cascadelab liens --city lausanne         estime les liens entre sites → dependencies.geojson
cascadelab map --city lausanne           ouvre la carte du quartier (serveur local)
cascadelab build --city lausanne         sites + liens estimés → graphe Parquet
cascadelab simulate scenarios/x.yaml     lance un scénario (Monte-Carlo, ou --model gnn)
cascadelab gnn entrainer                 entraîne le GNN rapide sur les simulations
cascadelab briefing                      note de crise de la dernière simulation (LLM local)
cascadelab cyber …                       cyber range isolé (voir cascadelab/cli_cyber.py)
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Annotated

import typer
import yaml

from cascadelab.cli_cyber import app as cyber_app
from cascadelab.cli_gnn import app as gnn_app
from cascadelab.core.config import available_cities, load_city

CityOpt = Annotated[str | None, typer.Option(help="Nom de la ville (cities/<nom>.yaml).")]

app = typer.Typer(help="CascadeLab : jumeau numérique et cascades entre infrastructures.")
app.add_typer(cyber_app, name="cyber")
app.add_typer(gnn_app, name="gnn")


@app.command()
def villes() -> None:
    """Liste les villes disponibles (fichiers cities/*.yaml)."""
    for name in available_cities():
        typer.echo(name)


@app.command()
def config(city: CityOpt = None) -> None:
    """Affiche la configuration complète d'une ville."""
    typer.echo(yaml.safe_dump(load_city(city), allow_unicode=True, sort_keys=False))


ZoneOpt = Annotated[
    str | None,
    typer.Option(
        help="demo (quartier de démo) ou ville (ville entière). "
        "Par défaut : la zone du dernier fetch de la ville."
    ),
]


def _zone(conf: dict, zone: str | None) -> str:
    """La zone demandée, sinon celle du dernier `fetch` de la ville (demo si aucun)."""
    from cascadelab.pipeline.run import active_zone, city_slug

    return zone or active_zone(city_slug(conf))


@app.command()
def fetch(
    city: CityOpt = None,
    zone: ZoneOpt = None,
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
        conf = load_city(city)
        report = fetch_city(conf, _zone(conf, zone), offline=offline)
    except urllib.error.URLError as e:
        typer.echo(f"Source injoignable ({e.reason}). Réessayer plus tard.", err=True)
        raise typer.Exit(code=1) from e
    except FileNotFoundError as e:
        typer.echo(f"Données brutes absentes : {e.filename}. Lancer sans --offline.", err=True)
        raise typer.Exit(code=1) from e
    except ValueError as e:  # ex. contour de la commune introuvable ou ambigu dans OSM
        typer.echo(str(e), err=True)
        raise typer.Exit(code=1) from e
    typer.echo(f"{report.city} · {report.zone.name} : {sum(report.counts.values())} sites")
    for (layer, kind), n in sorted(report.counts.items()):
        typer.echo(f"  {layer:<14} {kind:<18} {n}")
    if report.outside:
        typer.echo("Autour de la zone (sources des liens, marquées hors zone) :")
        for (layer, kind), n in sorted(report.outside.items()):
            typer.echo(f"  {layer:<14} {kind:<18} {n}")
    by_source = Counter(n.source for n in report.nodes)
    typer.echo("Par source : " + ", ".join(f"{s} {n}" for s, n in sorted(by_source.items())))
    c = report.conflation
    if c.merged or c.without_surface:
        typer.echo(
            f"Postes OSM rapprochés d'un poste OFEN : {c.merged} "
            f"(dont {c.by_osm_outline} par le contour OSM) · "
            f"postes OFEN sans contour publié : {c.without_surface}"
        )
    if c.by_line_end:
        typer.echo(f"Postes OSM > 36 kV par une ligne OFEN raccordée : {c.by_line_end}")
    h = report.hospitals
    if h is not None:
        year = f" {h.year}" if h.year else ""
        typer.echo(
            f"Hôpitaux OSM vérifiés avec la liste OFSP{year} : {len(h.confirmed)} confirmés, "
            f"{len(h.reclassified)} reclassés en clinique"
        )
        for name, reason in h.reclassified:
            typer.echo(f"  → clinique : {name} ({reason})")
    for w in report.warnings:
        typer.echo(f"Attention : {w}", err=True)
    typer.echo(f"Écrit : {report.output}")


@app.command()
def liens(city: CityOpt = None, zone: ZoneOpt = None) -> None:
    """Estime automatiquement les liens entre sites (règles de config/dependency_rules.yaml)."""
    from cascadelab.pipeline.run import link_city

    conf = load_city(city)
    zone = _zone(conf, zone)
    try:
        report = link_city(conf, zone)
    except FileNotFoundError as e:
        typer.echo(
            f"Pas encore de sites : {e.filename}. Lancer d'abord : cascadelab fetch --zone {zone}",
            err=True,
        )
        raise typer.Exit(code=1) from e
    typer.echo(f"{report.city} · {report.zone} : {len(report.links)} liens estimés")
    for r in report.rules:
        if r.skipped:
            typer.echo(f"  {r.rule:<32} ignorée : {r.skipped}")
            continue
        typer.echo(f"  {r.rule:<32} {r.links} lien(s), {r.targets} cible(s)")
        if r.unlinked:
            typer.echo(
                f"Attention : {r.rule} : sans source dans le rayon : {', '.join(r.unlinked)}"
            )
        if r.repli:
            typer.echo(
                f"  repli (au-delà du seuil, la source la plus proche) : {', '.join(r.repli)}"
            )
    typer.echo(f"Écrit : {report.output}")


@app.command("map")
def carte(
    city: CityOpt = None,
    zone: ZoneOpt = None,
    port: Annotated[int, typer.Option(help="Port local (127.0.0.1).")] = 8000,
    ouvrir: Annotated[
        bool, typer.Option("--ouvrir/--sans-ouvrir", help="Ouvrir le navigateur.")
    ] = True,
) -> None:
    """Affiche la carte des sites d'une ville dans le navigateur (reste sur cette machine)."""
    import json
    import logging
    import webbrowser

    # avancement de la préparation d'une ville (onglet Ville) visible dans ce terminal
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    from cascadelab.api import villes
    from cascadelab.api.local_server import default_routes, make_server
    from cascadelab.core.geo import resolve_zone
    from cascadelab.pipeline.run import city_slug, data_dir

    conf = load_city(city)
    zone = _zone(conf, zone)
    slug, zone_slug = city_slug(conf), resolve_zone(conf, zone).slug
    nodes = data_dir() / "processed" / slug / zone_slug / "nodes.geojson"
    if not nodes.exists():
        typer.echo(
            f"Pas encore de données pour {slug} ({zone_slug}). "
            f"Lancer d'abord : cascadelab fetch --city {slug} --zone {zone}",
            err=True,
        )
        raise typer.Exit(code=1)
    if "metadata" not in json.loads(nodes.read_text(encoding="utf-8")):
        typer.echo(
            f"Astuce : relancer « cascadelab fetch --city {slug} --zone {zone} --offline » "
            "pour afficher le contour de la zone (sans réseau).",
            err=True,
        )

    preparation = villes.Preparation()

    def cible(body: dict) -> tuple[dict, str, str]:
        """Ville et zone affichées par la carte (envoyées avec la requête), sinon
        celles du lancement : la carte peut avoir changé de ville depuis l'en-tête."""
        c = str(body.get("city") or slug)
        if c not in available_cities():
            raise ValueError(f"Ville inconnue : {c!r}")
        conf_c = load_city(c) if c != slug else conf
        z = str(body.get("zone") or (zone if c == slug else _zone(conf_c, None)))
        return conf_c, z, resolve_zone(conf_c, z).slug

    def lancer(body: dict) -> dict:
        """Bouton « Lancer » de l'onglet Scénario : même calcul que `simulate`."""
        from cascadelab.engine.lancer import (
            exclure_from_map,
            model_from_map,
            run_scenario,
            scenario_from_map,
        )
        from cascadelab.graph.build import load_graph

        conf_c, z, _ = cible(body)
        raw = {**scenario_from_map(body), "city": city_slug(conf_c)}
        res = run_scenario(
            raw,
            conf_c,
            z,
            load_graph(conf_c, z),
            model=model_from_map(body),
            exclure=exclure_from_map(body),
        )
        typer.echo(f"Scénario lancé depuis la carte : {res.record.run_id}")
        return {"run_id": res.record.run_id}

    def rediger_briefing(body: dict) -> dict:
        """Bouton « Rédiger » de la zone Briefing : LLM local, chiffres vérifiés."""
        from cascadelab.ai.briefing import appel_ollama, ecrire, rediger

        conf_c, _, z_slug = cible(body)
        dossier = data_dir() / "processed" / city_slug(conf_c) / z_slug
        b = rediger(dossier, appel_ollama(), "qwen2.5:3b")
        ecrire(dossier, b)
        return {"methode": b["methode"], "message": b["message"]}

    try:
        server = make_server(
            default_routes(data_dir()),
            port,
            simulate=lancer,
            briefing=rediger_briefing,
            extra={
                "/api/communes": lambda b: {
                    "pretes": villes.villes_pretes(),
                    "communes": villes.chercher(str(b.get("texte", ""))),
                },
                "/api/ville": lambda b: preparation.lancer(int(b["bfs"])),
                "/api/ville/etat": lambda b: preparation.etat(),
            },
        )
    except OSError as e:
        typer.echo(f"Port {port} occupé. Essayer : cascadelab map --port {port + 1}", err=True)
        raise typer.Exit(code=1) from e
    url = f"http://127.0.0.1:{port}/map/?city={slug}&zone={zone_slug}"
    typer.echo(f"Carte : {url}")
    typer.echo("Ctrl+C pour arrêter.")
    if ouvrir:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _graph_or_exit(conf: dict, zone: str, rebuild: bool = False):
    from cascadelab.graph.build import build_graph, load_graph
    from cascadelab.pipeline.run import city_slug

    try:
        g = build_graph(conf, zone) if rebuild else load_graph(conf, zone)
    except FileNotFoundError as e:
        slug = city_slug(conf)
        typer.echo(
            f"Pas de sites pour {slug} ({e.filename}). "
            f"Lancer d'abord : cascadelab fetch --city {slug} --zone {zone}",
            err=True,
        )
        raise typer.Exit(code=1) from e
    for w in g.warnings:
        typer.echo(f"Attention : {w}", err=True)
    return g


@app.command()
def build(city: CityOpt = None, zone: ZoneOpt = None) -> None:
    """Assemble le graphe (sites + liens estimés) et l'exporte en Parquet."""
    conf = load_city(city)
    g = _graph_or_exit(conf, _zone(conf, zone), rebuild=True)
    typer.echo(f"{len(g.nodes)} sites, {len(g.dependencies)} liens · version {g.version}")
    typer.echo(f"Écrit : {g.directory}")


@app.command()
def simulate(
    scenario: Annotated[Path, typer.Argument(exists=True, help="Fichier scenarios/*.yaml.")],
    model: Annotated[
        str, typer.Option(help="monte_carlo, ou gnn (après « cascadelab gnn entrainer »).")
    ] = "monte_carlo",
    city: CityOpt = None,
    zone: ZoneOpt = None,
    runs: Annotated[int | None, typer.Option(help="Nombre de tirages (remplace n_runs).")] = None,
    seed: Annotated[int | None, typer.Option(help="Graine (remplace celle du scénario).")] = None,
    top: Annotated[int, typer.Option(help="Nombre de lignes affichées.")] = 15,
) -> None:
    """Lance un scénario de cascade et enregistre un run rejouable dans data/runs/."""
    from cascadelab.engine.lancer import run_scenario
    from cascadelab.engine.scenario import load_scenario_file
    from cascadelab.pipeline.run import city_slug

    raw = load_scenario_file(scenario)
    conf = load_city(city or raw.get("city"))
    zone = _zone(conf, zone)
    g = _graph_or_exit(conf, zone)
    try:
        res = run_scenario(raw, conf, zone, g, runs, seed, model=model)
    except (ValueError, KeyError) as e:
        typer.echo(f"Impossible de lancer : {e}", err=True)
        raise typer.Exit(code=1) from e
    sc, impact, people, hectares = res.scenario, res.impact, res.people, res.hectares

    names = {
        n.id: f"{n.attrs.get('nom') or n.name or n.id} ({n.attrs.get('code') or n.kind})"
        for n in g.nodes
    }
    if impact.model == "gnn":
        typer.echo(f"{sc.name} · GNN · horizon {sc.horizon_min:g} min · {impact.runtime_ms:.1f} ms")
    else:
        typer.echo(
            f"{sc.name} · {impact.n_runs} tirages · graine {impact.seed} · "
            f"horizon {sc.horizon_min:g} min · {impact.runtime_ms:.0f} ms"
        )
    for f in sc.failures:
        if f.duration_min is not None:
            typer.echo(
                f"Durée de panne de {names[f.node_id]} : {f.duration_min:.0f} min "
                f"({f.duration_source})"
            )
        else:
            typer.echo(
                f"Durée de panne de {names[f.node_id]} : inconnue, en panne jusqu'à l'horizon"
            )
    typer.echo("\nSites touchés (probabilité de panne, IC 95 %, délai médian, retour médian) :")
    if impact.out_of_service_at_start:
        typer.echo(
            "Hors service dès le départ (moins de sources que min_sources) : "
            + ", ".join(names[i] for i in impact.out_of_service_at_start)
        )
    touched = sorted(
        (
            i
            for i, p in impact.failure_probability.items()
            if p > 0 and i not in impact.out_of_service_at_start and i not in hectares
        ),
        key=lambda i: (
            -impact.failure_probability[i],
            impact.time_to_failure_min.get(i, 0.0),
            names[i],
        ),
    )
    if not touched:
        typer.echo("  aucun")
    if impact.model == "gnn":
        typer.echo("  (GNN : probabilité prédite ; pas de délai, d'intervalle ni de retour)")
    for i in touched[:top]:
        if impact.model == "gnn":
            typer.echo(f"  {impact.failure_probability[i]:6.1%}  {names[i]}")
            continue
        lo, hi = impact.confidence_95[i]
        mode = impact.failure_mode[i].value
        back = impact.restored_at_min.get(i)
        retour = f"{back:6.0f} min" if back is not None else "     –    "
        typer.echo(
            f"  {impact.failure_probability[i]:6.1%}  [{lo:5.1%} – {hi:5.1%}]  "
            f"{impact.time_to_failure_min[i]:6.0f} min  {retour}  {mode:<13} {names[i]}"
        )
    if hectares:
        typer.echo(
            f"\nPersonnes touchées (espérance, OFS STATPOP) : {people['min']:,.0f} à "
            f"{people['max']:,.0f} (cases de 1 à 3 habitants publiées à 3)".replace(",", "'")
        )
    if res.patients:
        from cascadelab.engine.patients import patients_phrase

        typer.echo(patients_phrase(res.patients))
    if impact.risk_paths:
        typer.echo(
            "\nChemins les plus risqués (risque cumulé, Kotzanikolaou 2013, Stergiopoulos 2016) :"
        )
        for p in impact.risk_paths[: min(top, 5)]:
            chemin = " → ".join(names[x] for x in p["path"])
            typer.echo(f"  DR {p['cumulative_risk']:5.2f}  L {p['likelihood']:.2f}  {chemin}")
    typer.echo(f"\nRun : {res.run_file} (version des données {res.record.data_version})")
    typer.echo(f"Sur la carte : cascadelab map --city {city_slug(conf)} --zone {zone}")


@app.command()
def briefing(
    city: CityOpt = None,
    zone: ZoneOpt = None,
    sans_llm: Annotated[
        bool, typer.Option("--sans-llm", help="Résumé sans IA (faits recopiés).")
    ] = False,
    modele: Annotated[str, typer.Option(help="Modèle Ollama.")] = "qwen2.5:3b",
    ollama: Annotated[str, typer.Option(help="Adresse d'Ollama.")] = "http://127.0.0.1:11434",
) -> None:
    """Note de crise de la dernière simulation : faits du moteur + résumé du LLM local."""
    from cascadelab.ai.briefing import appel_ollama, ecrire, rediger
    from cascadelab.core.geo import resolve_zone
    from cascadelab.pipeline.run import city_slug, data_dir

    conf = load_city(city)
    zone = _zone(conf, zone)
    dossier = data_dir() / "processed" / city_slug(conf) / resolve_zone(conf, zone).slug
    if not (dossier / "simulation.json").exists():
        typer.echo("Pas de simulation : lancer d'abord cascadelab simulate <scénario>.", err=True)
        raise typer.Exit(code=1)
    appel = None if sans_llm else appel_ollama(ollama, modele)
    b = rediger(dossier, appel, modele)
    out = ecrire(dossier, b)
    typer.echo(b["note"])
    if b["message"]:
        typer.echo(
            f"\n{b['message']} Résumé sans IA gardé. Pour le LLM : "
            f"docker compose --profile ai up -d, puis "
            f"docker compose exec ollama ollama pull {modele}",
            err=True,
        )
    typer.echo(f"\nÉcrit : {out} (zone Briefing de la carte)")


if __name__ == "__main__":
    app()
