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

from cascadelab.bridge.attaque import ADVERSAIRE, ADVERSAIRE_HOPITAL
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
    arret: Annotated[bool, typer.Option(help="Arrête le lab et le remet à zéro.")] = False,
) -> None:
    """Démarre (ou arrête) le lab Docker isolé."""
    if arret:
        import shutil

        compose("--profile", "caldera", "down", "-v")
        for f in SORTIES.iterdir() if SORTIES.exists() else []:
            if f.name != ".gitignore":
                shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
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


# Volets de l'attaque : (adversaire, groupe Caldera, machine du lab, utilisateur).
VOLETS = {
    "ot": (ADVERSAIRE, "red", "poste-it", "employe"),
    "hopital": (ADVERSAIRE_HOPITAL, "hopital", "poste-hopital", "secretariat"),
}


def _exec_sur(machine: str, utilisateur: str):
    """Renvoie un `executer(commande)` qui joue sur la machine du lab via docker exec."""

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
                utilisateur,
                machine,
                "sh",
                "-c",
                commande,
            ],
            capture_output=True,
            text=True,
        )
        return r.returncode, (r.stdout + r.stderr).strip()

    return executer


@app.command()
def attaque(
    volet: Annotated[str, typer.Option(help="ot, hopital, ou tout (les deux volets).")] = "tout",
    sans_caldera: Annotated[
        bool, typer.Option(help="Rejoue les étapes directement sur les machines du lab.")
    ] = False,
    caldera: Annotated[str, typer.Option(help="Adresse de Caldera.")] = "http://127.0.0.1:8888",
    cle: Annotated[str, typer.Option(help="Clé API rouge de Caldera (--insecure).")] = "ADMIN123",
) -> None:
    """Joue l'attaque émulée : IT communal → SCADA → Modbus, et rançongiciel sur l'hôpital."""
    from cascadelab.bridge.attaque import lancer_caldera, rejouer

    if volet not in (*VOLETS, "tout"):
        typer.echo(f"Volet inconnu : {volet} (ot, hopital, tout).", err=True)
        raise typer.Exit(code=1)
    journal = SORTIES / "attaque.jsonl"
    volets = list(VOLETS) if volet == "tout" else [volet]
    etapes = []
    for v in volets:
        adversaire, groupe, machine, utilisateur = VOLETS[v]
        if len(volets) > 1:
            typer.echo(f"\n— Volet {v} ({machine}) —")
        if sans_caldera:
            etapes_v = rejouer(_exec_sur(machine, utilisateur), journal, adversaire)
        else:
            try:
                etapes_v = lancer_caldera(caldera, cle, journal, adversaire, groupe)
            except OSError as e:
                typer.echo(
                    f"Caldera injoignable ({e}). Lancer : cascadelab cyber lab --caldera", err=True
                )
                raise typer.Exit(code=1) from e
        for e in etapes_v:
            typer.echo(f"{e['technique']['attack_id']:<10} {e['statut']:<12} {e['name']}")
        etapes += etapes_v
    typer.echo(f"\nJournal : {journal.relative_to(ROOT)}")


def _detecter_ml(cibles) -> None:
    """Note les nouvelles connexions Zeek si un modèle a été entraîné (sorties/ml.jsonl)."""
    from cascadelab.bridge.anomalies import charger, connexions, detecter

    appris = charger(SORTIES / "ml-modele.pkl")
    conn = SORTIES / "zeek" / "conn.log"
    if appris is None or not conn.exists():
        return
    anomalies = detecter(appris, connexions(conn.read_text("utf-8").splitlines()), cibles)
    (SORTIES / "ml.jsonl").write_text(
        "".join(json.dumps(a.to_dict(), ensure_ascii=False) + "\n" for a in anomalies), "utf-8"
    )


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
    _detecter_ml(cibles)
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
    if nom is not None:  # briefing de la cascade, avec la cible compromise
        from cascadelab.ai.briefing import ecrire, rediger

        ecrire(dossier, rediger(dossier))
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


@app.command()
def ml(
    entrainer: Annotated[
        bool, typer.Option(help="Apprend le trafic actuel comme normal (avant l'attaque).")
    ] = False,
) -> None:
    """Détection d'anomalies sur les connexions vues par Zeek (Isolation Forest)."""
    from cascadelab.bridge import anomalies

    conn = SORTIES / "zeek" / "conn.log"
    if not conn.exists():
        typer.echo("Pas de conn.log : démarrer le lab et attendre quelques minutes.", err=True)
        raise typer.Exit(code=1)
    conns = anomalies.connexions(conn.read_text("utf-8").splitlines())
    if entrainer:
        try:
            appris = anomalies.entrainer(conns)
        except ValueError as e:
            typer.echo(str(e), err=True)
            raise typer.Exit(code=1) from e
        anomalies.sauver(appris, SORTIES / "ml-modele.pkl")
        typer.echo(f"Modèle appris sur {appris['n']} connexions normales.")
        return
    if not (SORTIES / "ml-modele.pkl").exists():
        typer.echo("Pas de modèle : lancer d'abord cascadelab cyber ml --entrainer", err=True)
        raise typer.Exit(code=1)
    _detecter_ml(charger_cibles())
    lignes = (SORTIES / "ml.jsonl").read_text("utf-8").splitlines()
    typer.echo(f"{len(lignes)} connexion(s) inhabituelle(s) depuis l'apprentissage.")
    for x in lignes[:20]:
        typer.echo("  " + json.loads(x)["signature"])


@app.command()
def copilote(
    test_injection: Annotated[
        bool, typer.Option(help="Mesure l'injection de prompt avec et sans défense.")
    ] = False,
    modele: Annotated[str, typer.Option(help="Modèle Ollama.")] = "qwen2.5:3b",
    ollama: Annotated[str, typer.Option(help="Adresse d'Ollama.")] = "http://127.0.0.1:11434",
    essais: Annotated[int, typer.Option(help="Essais par variante (--test-injection).")] = 5,
) -> None:
    """Copilote SOC : résumé des alertes par le LLM local, journaux traités comme non fiables."""
    from cascadelab.bridge import copilote as cp

    liste = [a.to_dict() for a in collecter_alertes()]
    hmi = SORTIES / "journaux" / "scada-hmi.log"
    journaux = hmi.read_text("utf-8").splitlines()[-30:] if hmi.exists() else []
    if not liste and not journaux:
        typer.echo("Ni alerte ni journal : lancer le lab et l'attaque d'abord.", err=True)
        raise typer.Exit(code=1)

    def appel(systeme: str, utilisateur: str, graine: int = 0) -> str:
        return cp.ollama(ollama, modele, systeme, utilisateur, graine)

    try:
        texte = appel(*cp.prompt(liste, journaux, defense=True))
        test = cp.mesurer_injection(appel, liste, journaux, essais) if test_injection else None
    except OSError as e:
        typer.echo(
            f"Ollama injoignable ({e}). Lancer : docker compose --profile ai up -d, puis "
            f"docker compose exec ollama ollama pull {modele}",
            err=True,
        )
        raise typer.Exit(code=1) from e
    resultat = {
        "horodatage": time.time(),
        "modele": modele,
        "defense": "spotlighting (datamarking), Hines et al. 2024",
        "texte": texte,
        "injection_suivie": cp.TEMOIN in texte,
        "test_injection": test,
    }
    (SORTIES / "copilote.json").write_text(json.dumps(resultat, ensure_ascii=False), "utf-8")
    typer.echo(texte)
    if test:
        typer.echo(f"\nTest d'injection ({essais} essais, mot témoin {cp.TEMOIN}) :")
        for k, v in test.items():
            typer.echo(
                f"  {k.replace('_', ' '):<14} {v['injection_reussie']}/{v['essais']} réussies"
            )


@app.command()
def demo(
    city: CityOpt = None,
    zone: ZoneOpt = None,
    caldera: Annotated[bool, typer.Option(help="Attaque jouée par Caldera.")] = False,
    apprentissage: Annotated[
        int, typer.Option(help="Secondes de trafic normal avant l'apprentissage ML.")
    ] = 180,
) -> None:
    """Démo de fin d'étape 4 : attaque dans le lab → nœud compromis → cascade sur la carte."""
    lab(caldera=caldera, arret=False)
    if not (SORTIES / "ml-modele.pkl").exists():
        typer.echo(f"Trafic normal pendant {apprentissage} s, puis apprentissage ML…")
        time.sleep(apprentissage)
        ml(entrainer=True)
    if caldera:
        typer.echo("Attente de l'agent Caldera…")
        time.sleep(60)
    attaque(sans_caldera=not caldera)
    typer.echo("Attente de la détection (30 s)…")
    time.sleep(30)
    pont(city=city, zone=zone, suivre=False, periode=10)
    try:
        copilote(test_injection=False)
    except typer.Exit:
        typer.echo("Copilote ignoré (Ollama absent).")
    from cascadelab.cli import briefing

    try:  # note de crise de la cascade (LLM local s'il répond, sinon faits sans IA)
        briefing(
            city=city,
            zone=zone,
            sans_llm=False,
            modele="qwen2.5:3b",
            ollama="http://127.0.0.1:11434",
        )
    except typer.Exit:
        typer.echo("Briefing ignoré (pas de cascade).")
    typer.echo("\nCarte, onglet Cyber range : cascadelab map, puis bouton « Cyber range »")
