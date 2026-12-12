"""Fiche de faits du briefing : tout ce que le texte a le droit de dire, calculé sans IA.

Les faits viennent uniquement des fichiers de la zone (data/processed/<ville>/<zone>/) :
simulation.json (dernier run du moteur), nodes.geojson (noms, types, adresses OSM) et,
si la cascade vient du cyber range, cyber.json. Aucun chiffre n'est ajouté ici.

Rubriques : message ETHANE de la doctrine JESIP (Joint Emergency Services
Interoperability Programme, Royaume-Uni), forme courte de M/ETHANE utilisée sous le
seuil d'incident majeur, qui reste une décision des services, pas du simulateur :
Exact location, Type of incident, Hazards, Access, Number of casualties, Emergency
services. Ce que le moteur ne calcule pas est écrit « non simulé ».
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Rubrique → titre affiché (ordre ETHANE)
RUBRIQUES = {
    "E-lieu": "Lieu exact",
    "T": "Type d'incident",
    "H": "Dangers (cascade)",
    "A": "Accès",
    "N": "Personnes touchées",
    "E-services": "Services de secours et de santé",
    "limites": "Limites du modèle",
}

TYPES = {
    "substation": ("poste électrique", "postes électriques"),
    "hospital": ("hôpital", "hôpitaux"),
    "clinic": ("clinique", "cliniques"),
    "police": ("poste de police", "postes de police"),
    "fire_station": ("caserne de pompiers", "casernes de pompiers"),
    "ambulance_station": ("base d'ambulances", "bases d'ambulances"),
    "water_pumping": ("station de pompage", "stations de pompage"),
    "water_treatment": ("station de traitement d'eau", "stations de traitement d'eau"),
    "water_reservoir": ("réservoir", "réservoirs"),
    "antenna": ("antenne", "antennes"),
    "metro_station": ("station de métro", "stations de métro"),
    "tram_stop": ("arrêt de tram", "arrêts de tram"),
    "bus_stop": ("arrêt de bus", "arrêts de bus"),
}
SANTE = ("hospital", "clinic")
SECOURS = ("police", "fire_station", "ambulance_station")
TRANSPORTS = ("metro_station", "tram_stop", "bus_stop")
MAX_LISTE = 6  # sites cités nommément par fait ; le reste est compté


def type_site(kind: str, n: int = 1) -> str:
    sing, plur = TYPES.get(kind, (kind, kind))
    return plur if n > 1 else sing


def entier(x: float) -> str:
    """1234.6 → « 1'235 » (séparateur suisse)."""
    return f"{round(x):,}".replace(",", "'")


def duree(minutes: float) -> str:
    m = round(minutes)
    if m < 60:
        return f"{m} min"
    h, r = divmod(m, 60)
    return f"{h} h {r:02d}" if r else f"{h} h"


def pourcent(p: float) -> str:
    return f"{round(p * 100)} %"


def lire_zone(dossier: Path) -> dict[str, Any]:
    """Fichiers de la zone utiles au briefing (cyber.json facultatif)."""
    sim = json.loads((dossier / "simulation.json").read_text("utf-8"))
    geo = json.loads((dossier / "nodes.geojson").read_text("utf-8"))
    sites = {
        f["properties"]["id"]: f["properties"]
        for f in geo.get("features", [])
        if f.get("geometry", {}).get("type") == "Point"
    }
    cyber = None
    if (dossier / "cyber.json").exists():
        c = json.loads((dossier / "cyber.json").read_text("utf-8"))
        if c.get("scenario") and c.get("scenario") == sim.get("scenario"):
            cyber = c
    # sites reliés par repli (aucun poste sous le seuil de la règle) : à signaler
    repli: set[str] = set()
    if (dossier / "dependencies.geojson").exists():
        deps = json.loads((dossier / "dependencies.geojson").read_text("utf-8"))
        repli = {
            f["properties"]["target"]
            for f in deps.get("features", [])
            if f["properties"].get("repli")
        }
    return {
        "sim": sim,
        "sites": sites,
        "meta": geo.get("metadata", {}),
        "cyber": cyber,
        "repli": repli,
    }


def _nom(p: dict) -> str:
    nom = p.get("nom") or p.get("name") or p.get("osm_name") or p.get("id")
    return f"{nom} ({p['code']})" if p.get("code") else str(nom)


def _adresse(p: dict) -> str | None:
    rue = " ".join(
        str(x)
        for x in (p.get("addr:street") or p.get("addr:place"), p.get("addr:housenumber"))
        if x
    )
    ville = " ".join(str(x) for x in (p.get("addr:postcode"), p.get("addr:city")) if x)
    return ", ".join(x for x in (rue, ville) if x) or None


def _liste(ids: list[str], sites: dict, etat: dict) -> str:
    """« A (code), probabilité 63 % ; B (code) » puis « et 4 autres »."""
    morceaux = []
    for i in ids[:MAX_LISTE]:
        s = etat[i]
        txt = _nom(sites.get(i, {"id": i}))
        if s["p"] < 1:
            txt += f", probabilité {pourcent(s['p'])}"
        if s.get("t_min"):
            txt += f", à T + {duree(s['t_min'])}"
        morceaux.append(txt)
    reste = len(ids) - MAX_LISTE
    return " ; ".join(morceaux) + (f" ; et {reste} autres" if reste > 0 else "")


def faits(zone: dict[str, Any]) -> list[dict[str, str]]:
    """Liste de faits {rubrique, texte}, dans l'ordre ETHANE."""
    sim, sites, cyber = zone["sim"], zone["sites"], zone["cyber"]
    etat = sim["sites"]
    initiaux = list(sim.get("initial", []))
    hectare = {i for i, p in sites.items() if p.get("layer") == "population"}
    hectare |= {i for i in etat if i.startswith("ofs:")}
    touches = sorted(
        (i for i, s in etat.items() if s["p"] > 0 and i not in initiaux and i not in hectare),
        key=lambda i: (-etat[i]["p"], etat[i].get("t_min") or 0, _nom(sites.get(i, {"id": i}))),
    )
    kind = lambda i: sites.get(i, {}).get("kind", "?")  # noqa: E731
    out: list[dict[str, str]] = []

    def f(rubrique: str, texte: str) -> None:
        out.append({"rubrique": rubrique, "texte": texte})

    # E · lieu exact
    zone_nom = (zone["meta"].get("zone") or {}).get("name")
    ville = zone["meta"].get("city_name")
    if ville or zone_nom:
        f("E-lieu", "Zone simulée : " + " · ".join(x for x in (ville, zone_nom) if x) + ".")
    for i in initiaux[:MAX_LISTE]:
        p = sites.get(i, {"id": i})
        adr = _adresse(p)
        f(
            "E-lieu",
            f"Site d'origine : {_nom(p)}, {type_site(kind(i))}"
            + (f", {adr}" if adr else ", adresse absente des données OSM")
            + ".",
        )
    if len(initiaux) > MAX_LISTE:
        f("E-lieu", f"Et {len(initiaux) - MAX_LISTE} autres sites d'origine.")
    for e in sim.get("events", []):
        lon, lat = e["center"]
        f(
            "E-lieu",
            f"Événement local centré sur {lat:.4f} N, {lon:.4f} E, "
            f"rayon {entier(e['radius_m'])} m.",
        )

    # T · type d'incident
    causes = {d.get("cause") for d in sim.get("durations", {}).values() if d.get("cause")}
    attaque = cyber is not None or any(str(c).startswith("attaque:") for c in causes)
    if attaque:
        cibles = [c for c in (cyber or {}).get("cibles", []) if c.get("compromise")]
        noms = ", ".join(c.get("nom") or c["id"] for c in cibles) or "cible du lab"
        detect = sorted({c["preuve_source"] for c in cibles if c.get("preuve_source")})
        f(
            "T",
            f"Cyberattaque émulée dans le lab isolé : cible compromise {noms}"
            + (f", détectée par {', '.join(detect)}" if detect else "")
            + " ; ses sites du graphe tombent en panne au départ.",
        )
    elif sim.get("events"):
        f("T", "Événement local : les sites dans le rayon tombent ensemble (cause commune).")
    if initiaux and not attaque:
        n = len(initiaux)
        types = sorted({kind(i) for i in initiaux})
        f(
            "T",
            f"Panne de départ de {n} site{'s' if n > 1 else ''} : "
            + ", ".join(type_site(k, n) for k in types)
            + ".",
        )

    # H · dangers : la cascade
    if touches:
        par_type: dict[str, int] = {}
        for i in touches:
            par_type[kind(i)] = par_type.get(kind(i), 0) + 1
        detail = ", ".join(
            f"{n} {type_site(k, n)}" for k, n in sorted(par_type.items(), key=lambda x: -x[1])
        )
        f("H", f"Sites touchés par la cascade, hors sites d'origine : {len(touches)} ({detail}).")
        temps = [etat[i]["t_min"] for i in touches if etat[i].get("t_min") is not None]
        if temps and min(temps) == max(temps):
            f("H", f"Pannes en cascade à T + {duree(min(temps))} (délai médian du moteur).")
        elif temps:
            f(
                "H",
                f"Première panne en cascade à T + {duree(min(temps))}, "
                f"dernière à T + {duree(max(temps))} (délais médians du moteur).",
            )
        sur = [i for i in touches if etat[i]["p"] >= 1]
        if len(sur) < len(touches):
            f(
                "H",
                f"{len(sur)} de ces sites tombent dans tous les tirages, les autres seulement "
                "dans une partie des tirages.",
            )
    else:
        f("H", "Aucun autre site ne tombe par cascade.")
    if sim.get("links"):
        f("H", f"Liens qui ont transmis la panne : {len(sim['links'])}.")
    if sim.get("out_of_service_at_start"):
        f(
            "H",
            "Hors service dès le départ (pas assez de sources) : "
            + _liste(sim["out_of_service_at_start"], sites, etat)
            + ".",
        )
    for i, d in sim.get("durations", {}).items():
        if d.get("min") is not None:
            f(
                "H",
                f"Remise en service de {_nom(sites.get(i, {'id': i}))} à T + {duree(d['min'])} "
                f"(source : {d.get('source') or 'durée saisie dans le scénario'}).",
            )
        else:
            f(
                "H",
                f"{_nom(sites.get(i, {'id': i}))} : durée de panne inconnue, en panne jusqu'à "
                f"la fin de la simulation (T + {duree(sim.get('horizon_min', 1440))}).",
            )
    gnn = sim.get("model") == "gnn"  # le GNN prédit les pannes, pas les instants
    sans_retour = [i for i in touches if etat[i].get("r_min") is None]
    if not gnn and touches and not sans_retour:
        fin = max(etat[i]["r_min"] for i in touches)
        f("H", f"Tous les sites touchés sont revenus à T + {duree(fin)} (médiane).")
    elif not gnn and sans_retour:
        f("H", f"Sites touchés sans retour avant la fin de la simulation : {len(sans_retour)}.")

    # A · accès
    trans = [i for i in touches if kind(i) in TRANSPORTS]
    if trans:
        f("A", f"Arrêts et stations de transport touchés : {len(trans)}. Itinéraires non simulés.")
    else:
        f("A", "Accès et itinéraires : non simulés par le moteur.")

    # N · personnes
    pa = sim.get("people_affected")
    if pa:
        f(
            "N",
            f"Personnes touchées (espérance, OFS STATPOP par hectare) : {entier(pa['min'])} "
            f"à {entier(pa['max'])} habitants.",
        )
    else:
        f("N", "Personnes touchées : non calculées (population OFS absente de la zone).")
    # patients hospitalisés : population à part des habitants (engine/patients.py)
    if sim.get("patients"):
        from cascadelab.engine.patients import patients_phrase

        f("N", patients_phrase(sim["patients"]))

    # E · services de secours et de santé
    sante = [i for i in touches + initiaux if kind(i) in SANTE]
    secours = [i for i in touches + initiaux if kind(i) in SECOURS]
    f("E-services", "Santé touchée : " + (_liste(sante, sites, etat) if sante else "aucune") + ".")
    f(
        "E-services",
        "Secours touchés : " + (_liste(secours, sites, etat) if secours else "aucun") + ".",
    )

    # Limites
    if gnn:
        moteur = "prédiction du GNN rapide (approximation du Monte-Carlo, sans instants de panne)"
    else:
        moteur = f"Monte-Carlo de {entier(sim['n_runs'])} tirages, graine {sim.get('seed')}"
    f(
        "limites",
        f"Liens entre sites estimés par règles (Mühlhofer et al. 2023), pas le réseau réel ; "
        f"{moteur}.",
    )
    repli = sorted(i for i in zone.get("repli", ()) if i in touches or i in initiaux)
    if repli:
        f(
            "limites",
            "Reliés au poste le plus proche faute de poste sous le seuil de la règle "
            f"(lien de repli, confiance faible) : {_liste(repli, sites, etat)}.",
        )
    exclus = sim.get("exclus")
    if exclus:
        n = exclus["sites"]
        f(
            "limites",
            f"Calcul sans les couches masquées sur la carte : {entier(n)} site"
            f"{'s' if n > 1 else ''} hors du calcul"
            + (", population non comptée" if "population" in exclus["couches"] else "")
            + (", liens ignorés" if "liens" in exclus["couches"] else "")
            + ".",
        )
    return out
