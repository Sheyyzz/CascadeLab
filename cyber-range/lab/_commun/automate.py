"""Automate Modbus/TCP émulé (station de pompage ou poste électrique).

Un seul fichier pour toutes les cibles OT du lab : le rôle vient de la variable
`ROLE`. Table Modbus (adresses à partir de 0) :

    rôle     | bobine 0 (commande)       | registre 0     | registre 1
    pompage  | pompe en marche (1 = oui) | débit (l/s)    | niveau du réservoir (%)
    poste    | disjoncteur fermé (1)     | puissance (kW) | –

L'état est écrit chaque seconde dans /etat/<nom>.json (lu par `cascadelab cyber
etat`). Les valeurs physiques sont des ordres de grandeur pour l'affichage, pas
des données de Lausanne.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

from modbus import Memoire, servir

ROLE = os.environ.get("ROLE", "pompage")
NOM = os.environ.get("NOM", f"automate-{ROLE}")
ETAT = Path(os.environ.get("ETAT_DIR", "/etat"))
PORT = int(os.environ.get("PORT", "502"))


def pas(mem: Memoire, niveau: float) -> tuple[dict, float]:
    """Un pas d'une seconde du modèle physique."""
    marche = mem.bobines[0]
    if ROLE == "pompage":
        niveau = min(100.0, niveau + 0.5) if marche else max(0.0, niveau - 0.5)
        mem.registres[0:2] = [120 if marche else 0, round(niveau)]
        return {
            "pompe_en_marche": marche,
            "debit_l_s": mem.registres[0],
            "niveau_pct": mem.registres[1],
        }, niveau
    mem.registres[0] = 8000 if marche else 0
    return {"disjoncteur_ferme": marche, "puissance_kw": mem.registres[0]}, niveau


async def boucle(mem: Memoire) -> None:
    ETAT.mkdir(parents=True, exist_ok=True)
    niveau = 80.0
    while True:
        etat, niveau = pas(mem, niveau)
        etat |= {"nom": NOM, "role": ROLE, "horodatage": time.time()}
        tmp = ETAT / f".{NOM}.json"
        tmp.write_text(json.dumps(etat), encoding="utf-8")
        tmp.replace(ETAT / f"{NOM}.json")
        await asyncio.sleep(1)


async def main() -> None:
    mem = Memoire()
    mem.bobines[0] = True  # en service au démarrage
    print(f"{NOM} ({ROLE}) : Modbus/TCP sur le port {PORT}", flush=True)
    await asyncio.gather(boucle(mem), servir(mem, PORT))


if __name__ == "__main__":
    asyncio.run(main())
