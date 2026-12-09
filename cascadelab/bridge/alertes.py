"""Alertes de détection du lab, ramenées à un même format.

Sources :
- Suricata (`eve.json`, événements `alert`) : `alert.severity` est la priorité de
  la règle, 1 = la plus haute (documentation Suricata, « Meta keywords ») ;
  1 → high, 2 → medium, 3 et plus → low.
- Wazuh (`alerts.json`) : niveau de la règle, 12 = « High importance event »
  (documentation Wazuh, « Rules classification ») ; ≥ 12 → high, 7 à 11 →
  medium, sinon low. La machine vient du chemin `/lab/<machine>/…` (convention
  du compose).
- Anomalies ML (`ml.jsonl`, voir cascadelab/bridge/anomalies.py) : toujours
  « medium », elles appuient l'analyse sans déclencher seules de cascade.
Zeek ne lève pas d'alertes ici : ses journaux nourrissent le modèle ML.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime

from cascadelab.bridge.cibles import SEVERITES, Cible, cible_de

TECHNIQUE = re.compile(r"\b(T\d{4}(?:\.\d{3})?|AML\.T\d{4}(?:\.\d{3})?)\b")


@dataclass(frozen=True)
class Alerte:
    horodatage: float  # secondes depuis 1970 (UTC)
    source: str  # suricata, wazuh, ml
    severite: str  # low, medium, high
    signature: str
    machine: str  # machine du lab concernée (nom du compose), "" si inconnue
    cible: str  # id de la cible du lab, "" si inconnue
    technique: str  # ATT&CK ou ATLAS quand la règle la cite
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _ts(texte: str) -> float:
    return datetime.strptime(texte, "%Y-%m-%dT%H:%M:%S.%f%z").timestamp()


def _nom(ip_ou_nom: str, cibles: list[Cible]) -> str:
    for c in cibles:
        for nom, ip in c.hosts.items():
            if ip_ou_nom in (nom, ip):
                return nom
    return ""


def depuis_suricata(lignes: Iterable[str], cibles: list[Cible]) -> list[Alerte]:
    out = []
    for ligne in lignes:
        e = json.loads(ligne)
        if e.get("event_type") != "alert":
            continue
        a = e["alert"]
        sev = "high" if a["severity"] <= 1 else "medium" if a["severity"] == 2 else "low"
        machine = _nom(e["dest_ip"], cibles)
        c = cible_de(machine, cibles) if machine else None
        m = TECHNIQUE.search(a["signature"])
        out.append(
            Alerte(
                _ts(e["timestamp"]),
                "suricata",
                sev,
                a["signature"],
                machine,
                c.id if c else "",
                m.group(1) if m else "",
                f"{e['src_ip']} → {e['dest_ip']}:{e.get('dest_port', '')}",
            )
        )
    return out


def depuis_wazuh(lignes: Iterable[str], cibles: list[Cible]) -> list[Alerte]:
    out = []
    for ligne in lignes:
        e = json.loads(ligne)
        r = e["rule"]
        if "cascadelab" not in r.get("groups", []):
            continue  # seules les règles du lab (local_rules.xml)
        niveau = int(r["level"])
        sev = "high" if niveau >= 12 else "medium" if niveau >= 7 else "low"
        chemin = (e.get("syscheck") or {}).get("path") or e.get("location", "")
        morceaux = chemin.split("/")
        machine = morceaux[2] if chemin.startswith("/lab/") and len(morceaux) > 2 else ""
        c = cible_de(machine, cibles) if machine else None
        mitre = (r.get("mitre") or {}).get("id") or []
        m = TECHNIQUE.search(r["description"])
        out.append(
            Alerte(
                _ts(e["timestamp"]),
                "wazuh",
                sev,
                r["description"],
                machine,
                c.id if c else "",
                mitre[0] if mitre else (m.group(1) if m else ""),
                f"règle {r['id']}, niveau {niveau}",
            )
        )
    return out


def depuis_ml(lignes: Iterable[str]) -> list[Alerte]:
    return [Alerte(**json.loads(ligne)) for ligne in lignes if ligne.strip()]


def compromises(alertes: list[Alerte], cibles: list[Cible]) -> dict[str, list[Alerte]]:
    """Cibles confirmées compromises : au moins une alerte d'une de leurs sources
    de détection, de sévérité ≥ `min_severity` (target.yaml). Renvoie, pour
    chacune, ses alertes dans l'ordre du temps."""
    out = {}
    for c in cibles:
        seuil = SEVERITES.index(c.min_severity)
        preuves = sorted(
            (
                a
                for a in alertes
                if a.cible == c.id
                and a.source in c.sources
                and SEVERITES.index(a.severite) >= seuil
            ),
            key=lambda a: a.horodatage,
        )
        if preuves:
            out[c.id] = preuves
    return out
