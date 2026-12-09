"""Détection d'anomalies ML sur le trafic du lab (Zeek `conn.log`).

Méthode : Isolation Forest (Liu, Ting et Zhou, « Isolation Forest », IEEE ICDM
2008), implémentation scikit-learn. Paramètres de l'article : 100 arbres
(t = 100), sous-échantillons de 256 connexions (ψ = 256), anomalie quand le
score s(x, n) dépasse 0,5 (`contamination="auto"` dans scikit-learn applique ce
seuil). Le modèle apprend le trafic normal du lab (scrutation Modbus du SCADA)
puis note les connexions suivantes.

Caractéristiques d'une connexion (champs de Zeek) : port de destination, durée,
octets et paquets dans chaque sens. Une anomalie est une alerte « medium » :
elle appuie l'analyse (copilote, carte) sans déclencher seule de cascade.
"""

from __future__ import annotations

import json
import pickle
from collections.abc import Iterable
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest

from cascadelab.bridge.alertes import Alerte
from cascadelab.bridge.cibles import Cible, cible_de

CHAMPS = ("id.resp_p", "duration", "orig_bytes", "resp_bytes", "orig_pkts", "resp_pkts")


def connexions(lignes: Iterable[str]) -> list[dict]:
    return [json.loads(x) for x in lignes if x.strip()]


def matrice(conns: list[dict]) -> np.ndarray:
    return np.array([[float(c.get(k) or 0) for k in CHAMPS] for c in conns]).reshape(
        -1, len(CHAMPS)
    )


def entrainer(conns: list[dict], graine: int = 42) -> dict:
    if len(conns) < 50:
        raise ValueError(f"{len(conns)} connexions : laisser tourner le lab quelques minutes.")
    modele = IsolationForest(
        n_estimators=100,
        max_samples=min(256, len(conns)),
        contamination="auto",
        random_state=graine,
    ).fit(matrice(conns))
    return {"modele": modele, "jusqu_a": max(c["ts"] for c in conns), "n": len(conns)}


def detecter(appris: dict, conns: list[dict], cibles: list[Cible]) -> list[Alerte]:
    nouvelles = [c for c in conns if c["ts"] > appris["jusqu_a"]]
    if not nouvelles:
        return []
    m = appris["modele"]
    scores = -m.score_samples(matrice(nouvelles))  # s(x, n) de l'article
    out = []
    for c, s, anormal in zip(nouvelles, scores, m.predict(matrice(nouvelles)) == -1, strict=True):
        if not anormal:
            continue
        dest = c["id.resp_h"]
        cible = cible_de(dest, cibles)
        machine = next((n for n, ip in cible.hosts.items() if ip == dest), "") if cible else ""
        out.append(
            Alerte(
                c["ts"],
                "ml",
                "medium",
                f"Connexion inhabituelle vers {dest}:{c['id.resp_p']} "
                f"(Isolation Forest, score {s:.2f})",
                machine,
                cible.id if cible else "",
                "",
                f"{c['id.orig_h']} → {dest}:{c['id.resp_p']} {c.get('service') or c['proto']}",
            )
        )
    return out


def sauver(appris: dict, chemin: Path) -> None:
    chemin.write_bytes(pickle.dumps(appris))


def charger(chemin: Path) -> dict | None:
    # fichier écrit par `cascadelab cyber ml --entrainer` sur ta machine uniquement
    return pickle.loads(chemin.read_bytes()) if chemin.exists() else None  # noqa: S301
