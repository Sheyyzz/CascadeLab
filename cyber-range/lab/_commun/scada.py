"""Serveur SCADA du lab : interroge les automates et sert une IHM web.

- Scrutation : toutes les `PERIODE_S` secondes, lit la bobine 0 et les registres
  0-1 de chaque équipement (trafic Modbus normal, base de la détection ML).
- IHM : HTTP sur le port 8080, authentification Basic (RFC 7617).
    GET  /etat                                   état de tous les équipements
    POST /commande {"equipement": "pompe", "valeur": 0}   écrit la bobine 0
- Journal : une ligne JSON par requête dans /journaux/scada-hmi.log, lue par
  Wazuh. Le User-Agent y est recopié tel quel : c'est le champ que le test
  d'injection de prompt utilise (donnée non fiable, voir detection/README.md).

Le serveur est sur les deux réseaux (IT et OT) : c'est le point de passage que
l'attaque emprunte, comme dans les attaques documentées contre l'OT.
"""

from __future__ import annotations

import base64
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import modbus

EQUIPEMENTS = dict(
    e.split("=") for e in os.environ.get("EQUIPEMENTS", "pompe=plc-pompage").split(",")
)
UTILISATEUR = os.environ["SCADA_UTILISATEUR"]
MOT_DE_PASSE = os.environ["SCADA_MOT_DE_PASSE"]
PERIODE_S = float(os.environ.get("PERIODE_S", "5"))
JOURNAL = Path(os.environ.get("JOURNAL", "/journaux/scada-hmi.log"))
verrou = threading.Lock()


def journaliser(**champs) -> None:
    ligne = json.dumps({"horodatage": time.time(), "programme": "scada-hmi", **champs})
    with verrou, JOURNAL.open("a", encoding="utf-8") as f:
        f.write(ligne + "\n")


def lire(nom: str) -> dict:
    hote = EQUIPEMENTS[nom]
    return {
        "commande": int(modbus.lire_bobines(hote, 0, 1)[0]),
        "registres": modbus.lire_registres(hote, 0, 2),
    }


def scruter() -> None:
    while True:
        for nom in EQUIPEMENTS:
            try:
                lire(nom)
            except OSError as e:
                journaliser(evenement="scrutation_echec", equipement=nom, detail=str(e))
        time.sleep(PERIODE_S)


class IHM(BaseHTTPRequestHandler):
    def _auth(self) -> str | None:
        entete = self.headers.get("Authorization", "")
        if not entete.startswith("Basic "):
            return None
        try:
            user, _, mdp = base64.b64decode(entete[6:]).decode().partition(":")
        except ValueError:
            return None
        return user if (user, mdp) == (UTILISATEUR, MOT_DE_PASSE) else f"!{user}"

    def _repondre(self, statut: int, corps: dict, utilisateur: str | None, **detail) -> None:
        donnees = json.dumps(corps).encode()
        self.send_response(statut)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(donnees)))
        self.end_headers()
        self.wfile.write(donnees)
        journaliser(
            evenement="ihm_requete",
            ip=self.client_address[0],
            utilisateur=(utilisateur or "").lstrip("!"),
            authentifie=bool(utilisateur) and not utilisateur.startswith("!"),
            methode=self.command,
            chemin=self.path,
            statut=statut,
            user_agent=self.headers.get("User-Agent", ""),
            **detail,
        )

    def _refus(self, utilisateur: str | None) -> bool:
        if utilisateur and not utilisateur.startswith("!"):
            return False
        self._repondre(401, {"erreur": "authentification"}, utilisateur)
        return True

    def do_GET(self) -> None:  # noqa: N802
        u = self._auth()
        if self._refus(u):
            return
        if self.path != "/etat":
            return self._repondre(404, {"erreur": "inconnu"}, u)
        self._repondre(200, {n: lire(n) for n in EQUIPEMENTS}, u)

    def do_POST(self) -> None:  # noqa: N802
        u = self._auth()
        if self._refus(u):
            return
        try:
            corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            nom, valeur = corps["equipement"], bool(int(corps["valeur"]))
            modbus.ecrire_bobine(EQUIPEMENTS[nom], 0, valeur)
        except (KeyError, ValueError, TypeError):
            return self._repondre(400, {"erreur": "commande invalide"}, u)
        self._repondre(200, {"ok": True}, u, equipement=nom, valeur=int(valeur))

    def log_message(self, *args) -> None:  # journal JSON à la place
        pass


if __name__ == "__main__":
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=scruter, daemon=True).start()
    print(f"SCADA : IHM sur :8080, équipements {EQUIPEMENTS}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), IHM).serve_forever()
