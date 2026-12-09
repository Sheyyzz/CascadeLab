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
