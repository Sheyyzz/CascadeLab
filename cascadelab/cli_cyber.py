"""Sous-commandes `cascadelab cyber …` : piloter le cyber range isolé (étape 4).

cascadelab cyber lab              démarre le lab (docker compose, réseaux internes)
cascadelab cyber lab --arret      l'arrête et efface ses volumes
cascadelab cyber etat             état des automates et des cibles
"""

from __future__ import annotations

import json
import os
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


CALDERA_IMAGE = "cascadelab/caldera:5.3.0"
CALDERA_SRC = ROOT / "cyber-range" / "attack" / "caldera" / "src"


def construire_caldera() -> None:
    """Clone Caldera 5.3.0 (avec ses plugins) et construit son image, une seule fois."""
    if (
        subprocess.run(
            ["docker", "image", "inspect", CALDERA_IMAGE], capture_output=True
        ).returncode
        == 0
    ):
        return
    if not CALDERA_SRC.exists():
        typer.echo("Clonage de MITRE Caldera 5.3.0…")
        subprocess.run(
            [
                "git",
                "-c",
                "core.autocrlf=false",
                "clone",
                "--recursive",
                "--depth",
                "1",
                "--shallow-submodules",
                "--branch",
                "5.3.0",
                "https://github.com/mitre/caldera.git",
                str(CALDERA_SRC),
            ],
            check=True,
        )
    typer.echo("Construction de l'image Caldera (10 à 20 min la première fois)…")
    subprocess.run(
        ["docker", "build", "--build-arg", "VARIANT=slim", "-t", CALDERA_IMAGE, str(CALDERA_SRC)],
        check=True,
    )


@app.command()
def lab(
    caldera: Annotated[bool, typer.Option(help="Ajoute le serveur MITRE Caldera.")] = False,
    arret: Annotated[bool, typer.Option(help="Arrête le lab et efface ses volumes.")] = False,
) -> None:
    """Démarre (ou arrête) le lab Docker isolé."""
    if arret:
        compose("--profile", "caldera", "down", "-v")
        return
    for d in ("etat", "journaux"):
        (SORTIES / d).mkdir(parents=True, exist_ok=True)
    if caldera:
        construire_caldera()
        os.environ["CALDERA_URL"] = "http://10.10.0.5:8888"
        compose("--profile", "caldera", "up", "-d")
        typer.echo(
            "Caldera : http://127.0.0.1:8888 (red / admin). Attaque : cascadelab cyber attaque"
        )
    else:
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


@app.command()
def attaque(
    sans_caldera: Annotated[
        bool, typer.Option(help="Rejoue les mêmes étapes directement sur poste-it.")
    ] = False,
    caldera: Annotated[str, typer.Option(help="Adresse de Caldera.")] = "http://127.0.0.1:8888",
    cle: Annotated[str, typer.Option(help="Clé API rouge de Caldera (--insecure).")] = "ADMIN123",
) -> None:
    """Joue l'attaque émulée : poste IT → IHM SCADA → commandes Modbus → faux chiffrement."""
    from cascadelab.bridge.attaque import lancer_caldera, rejouer

    journal = SORTIES / "attaque.jsonl"
    if sans_caldera:

        def executer(commande: str) -> tuple[int, str]:
            r = subprocess.run(
                [
                    "docker",
                    "compose",
                    "-f",
                    str(COMPOSE),
                    "exec",
                    "-T",
                    "-u",
                    "employe",
                    "poste-it",
                    "sh",
                    "-c",
                    commande,
                ],
                capture_output=True,
                text=True,
            )
            return r.returncode, (r.stdout + r.stderr).strip()

        etapes = rejouer(executer, journal)
    else:
        try:
            etapes = lancer_caldera(caldera, cle, journal)
        except OSError as e:
            typer.echo(
                f"Caldera injoignable ({e}). Lancer : cascadelab cyber lab --caldera", err=True
            )
            raise typer.Exit(code=1) from e
    for e in etapes:
        typer.echo(f"{e['technique']['attack_id']:<10} {e['statut']:<12} {e['name']}")
    typer.echo(f"Journal : {journal.relative_to(ROOT)}")


def collecter_alertes() -> list:
    """Lit les sorties de détection du lab et écrit sorties/alertes.json."""
    from cascadelab.bridge.alertes import depuis_ml, depuis_suricata, depuis_wazuh

    cibles = charger_cibles()
    eve = SORTIES / "suricata" / "eve.json"
    alertes = depuis_suricata(eve.read_text("utf-8").splitlines() if eve.exists() else [], cibles)
    # alerts.json reste dans le conteneur Wazuh (droits de son utilisateur) : lu par exec
    r = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(COMPOSE),
            "exec",
            "-T",
            "wazuh",
            "cat",
            "/var/ossec/logs/alerts/alerts.json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    alertes += depuis_wazuh(r.stdout.splitlines() if r.returncode == 0 else [], cibles)
    ml = SORTIES / "ml.jsonl"
    alertes += depuis_ml(ml.read_text("utf-8").splitlines() if ml.exists() else [])
    alertes.sort(key=lambda a: a.horodatage)
    (SORTIES / "alertes.json").write_text(
        json.dumps([a.to_dict() for a in alertes], ensure_ascii=False, indent=1), "utf-8"
    )
    return alertes


@app.command()
def alertes() -> None:
    """Alertes de détection du lab et cibles confirmées compromises."""
    from cascadelab.bridge.alertes import compromises

    liste = collecter_alertes()
    for a in liste:
        heure = time.strftime("%H:%M:%S", time.localtime(a.horodatage))
        typer.echo(f"{heure} {a.source:<8} {a.severite:<6} {a.machine or '?':<12} {a.signature}")
    if not liste:
        typer.echo("Aucune alerte. Le lab tourne-t-il ? (cascadelab cyber lab)")
    typer.echo("\nCibles compromises (alerte de sévérité suffisante d'une source de la cible) :")
    for cible, preuves in compromises(liste, charger_cibles()).items() or [("aucune", [])]:
        typer.echo(f"  {cible}" + (f" : {preuves[0].signature}" if preuves else ""))


CityOpt = Annotated[str | None, typer.Option(help="Nom de la ville (cities/<nom>.yaml).")]
ZoneOpt = Annotated[str | None, typer.Option(help="Zone (par défaut : celle du dernier fetch).")]


def _pont_une_fois(city: str | None, zone: str | None, deja: set[str]) -> set[str]:
    """Un passage : alertes → cibles compromises → (nouvelle) cascade → cyber.json."""
    import yaml

    from cascadelab.bridge.alertes import compromises
    from cascadelab.bridge.pont import etat_cyber, retirer_manquants, scenario_attaque
    from cascadelab.cli import _graph_or_exit, _zone, simulate
    from cascadelab.core.config import load_city
    from cascadelab.core.geo import resolve_zone
    from cascadelab.pipeline.run import city_slug, data_dir

    conf = load_city(city)
    zone = _zone(conf, zone)
    g = _graph_or_exit(conf, zone)
    cibles = charger_cibles()
    liste = collecter_alertes()
    comp = compromises(liste, cibles)
    nom = None
    if comp and set(comp) != deja:
        raw = retirer_manquants(
            scenario_attaque(comp, cibles, city_slug(conf)), g.nodes, g.dependencies
        )
        typer.echo(f"Cibles compromises : {', '.join(comp)}")
        if raw["failures"]:
            chemin = SORTIES / "scenario-attaque.yaml"
            chemin.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), "utf-8")
            simulate(
                scenario=chemin,
                model="monte_carlo",
                city=city,
                zone=zone,
                runs=None,
                seed=None,
                top=10,
            )
            nom = raw["name"]
        else:
            typer.echo("Aucun nœud du graphe touché (cibles sans site correspondant dans la zone).")
    dossier = data_dir() / "processed" / city_slug(conf) / resolve_zone(conf, zone).slug
    etat = etat_cyber(cibles, liste, comp, g.nodes, g.dependencies, SORTIES, nom)
    precedent = dossier / "cyber.json"
    if nom is None and precedent.exists():  # garder le nom du dernier scénario cyber
        etat["scenario"] = json.loads(precedent.read_text("utf-8")).get("scenario")
    precedent.write_text(json.dumps(etat, ensure_ascii=False), "utf-8")
    return set(comp)


@app.command()
def pont(
    city: CityOpt = None,
    zone: ZoneOpt = None,
    suivre: Annotated[bool, typer.Option(help="Surveille les alertes en continu.")] = False,
    periode: Annotated[int, typer.Option(help="Secondes entre deux lectures (--suivre).")] = 10,
) -> None:
    """Cibles compromises → panne de leurs nœuds → cascade, visible sur la carte."""
    deja = _pont_une_fois(city, zone, set())
    if not deja:
        typer.echo("Aucune cible compromise pour l'instant.")
    while suivre:
        time.sleep(periode)
        deja = _pont_une_fois(city, zone, deja) or deja
