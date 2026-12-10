"""Attaque émulée : chaîne Caldera de `cyber-range/attack/caldera/`.

Deux façons de la jouer, avec les mêmes fichiers de capacités :
- `lancer_caldera` : crée une opération par l'API REST v2 de Caldera (l'agent
  sandcat de poste-it exécute les étapes) et attend la fin ;
- `rejouer` : exécute les mêmes commandes, dans le même ordre, directement sur
  poste-it (`docker compose exec`), pour tester sans construire Caldera.
Chaque étape jouée est ajoutée à `cyber-range/sorties/attaque.jsonl`.
"""

from __future__ import annotations

import json
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

import yaml

from cascadelab.core.config import ROOT

CALDERA = ROOT / "cyber-range" / "attack" / "caldera"
ADVERSAIRE = "3e2c7a10-5b7d-4f0e-8c1a-0c5cade1ab01"  # IT communal → OT (groupe red)
ADVERSAIRE_HOPITAL = "3e2c7a10-5b7d-4f0e-8c1a-0c5cade1ab02"  # rançongiciel (groupe hopital)
PLANIFICATEUR_ATOMIC = "aaa7c857-37a0-4c4a-85f7-4e9f7f30e31a"  # data/planners de Caldera
SOURCE_BASIC = "ed32b9c3-9593-4c33-b0db-e2007315096b"  # plugin stockpile


def chaine(adversaire: str = ADVERSAIRE, dossier: Path = CALDERA) -> list[dict]:
    """Les étapes dans l'ordre du profil d'adversaire demandé."""
    profils = {
        yaml.safe_load(f.read_text("utf-8"))["id"]: yaml.safe_load(f.read_text("utf-8"))
        for f in (dossier / "adversaries").glob("*.yml")
    }
    adv = profils[adversaire]
    capacites = {}
    for f in (dossier / "abilities").glob("*/*.yml"):
        for a in yaml.safe_load(f.read_text("utf-8")):
            capacites[a["id"]] = a
    return [capacites[i] for i in adv["atomic_ordering"]]


def noter(journal: Path, etape: dict, statut: str, sortie: str = "") -> None:
    journal.parent.mkdir(parents=True, exist_ok=True)
    ligne = {
        "horodatage": time.time(),
        "etape": etape["name"],
        "technique": etape["technique"]["attack_id"],
        "technique_nom": etape["technique"]["name"],
        "tactique": etape["tactic"],
        "statut": statut,
        "sortie": sortie[-2000:],
    }
    with journal.open("a", encoding="utf-8") as f:
        f.write(json.dumps(ligne, ensure_ascii=False) + "\n")


def rejouer(
    executer: Callable[[str], tuple[int, str]],
    journal: Path,
    adversaire: str = ADVERSAIRE,
    pause_s: float = 2.0,
) -> list[dict]:
    """Exécute chaque commande avec `executer(commande) -> (code, sortie)`."""
    faites = []
    for etape in chaine(adversaire):
        code, sortie = executer(etape["platforms"]["linux"]["sh"]["command"])
        statut = "réussie" if code == 0 else f"échec ({code})"
        noter(journal, etape, statut, sortie)
        faites.append({**etape, "statut": statut, "sortie": sortie})
        time.sleep(pause_s)
    return faites


def _api(url: str, cle: str, chemin: str, corps: dict | None = None) -> dict | list:
    req = urllib.request.Request(
        url.rstrip("/") + "/api/v2" + chemin,
        data=None if corps is None else json.dumps(corps).encode(),
        headers={"KEY": cle, "Content-Type": "application/json"},
        method="GET" if corps is None else "POST",
    )
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


def lancer_caldera(
    url: str,
    cle: str,
    journal: Path,
    adversaire: str = ADVERSAIRE,
    groupe: str = "red",
    attente_s: float = 900,
) -> list[dict]:
    """Crée l'opération Caldera, attend sa fin, note les étapes jouées."""
    agents = [a for a in _api(url, cle, "/agents") if a.get("group") == groupe]
    if not agents:
        raise RuntimeError(
            f"Aucun agent Caldera dans le groupe {groupe} : le poste est-il démarré ?"
        )
    op = _api(
        url,
        cle,
        "/operations",
        {
            "name": f"cascadelab-{groupe}-{time.strftime('%Y%m%d-%H%M%S')}",
            "adversary": {"adversary_id": adversaire},
            "planner": {"id": PLANIFICATEUR_ATOMIC},
            "source": {"id": SOURCE_BASIC},
            "group": groupe,
            "auto_close": True,
            "jitter": "2/4",
        },
    )
    fin = time.time() + attente_s
    while _api(url, cle, f"/operations/{op['id']}")["state"] not in ("finished", "cleanup"):
        if time.time() > fin:
            raise TimeoutError(f"Opération {op['id']} pas finie après {attente_s:.0f} s")
        time.sleep(5)
    par_id = {e["id"]: e for e in chaine(adversaire)}
    faites = []
    for lien in sorted(_api(url, cle, f"/operations/{op['id']}/links"), key=lambda x: x["finish"]):
        etape = par_id.get(lien["ability"]["ability_id"])
        if etape is None:
            continue
        statut = "réussie" if lien["status"] == 0 else f"échec ({lien['status']})"
        noter(journal, etape, statut)
        faites.append({**etape, "statut": statut})
    return faites
