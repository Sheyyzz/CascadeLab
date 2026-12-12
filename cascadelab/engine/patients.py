"""Nombre de patients hospitalisés touchés par un scénario, à part des habitants.

Les habitants (hectares STATPOP, `personnes.py`) comptent les personnes qui vivent
dans la zone. Les patients hospitalisés sont une autre population : celle qui est
dans les hôpitaux et les cliniques au moment de la panne. Chaque site reconnu dans
la liste de l'OFSP porte le nombre moyen de patients présents
(journées de soins ÷ jours de l'année, `pipeline/sources/ofsp.py`).

Comme pour les habitants, le nombre attendu est l'espérance de la somme :

    E[N] = Σ_s p_s · n_s

où p_s est la part des tirages où le site s est en panne. Deux sommes séparées, sans
répartition entre les sites d'un même établissement (choix du 12 déc. 2026) :
- **exact** : sites qui accueillent tous les patients de leur établissement (son
  seul site d'hospitalisation), ou aucun (site publié sans hospitalisation) ;
- **au plus** : sites d'un établissement qui hospitalise sur plusieurs sites (ex. le
  CHUV) : on ne sait pas combien de ses patients sont sur ce site, seulement qu'ils
  sont au plus le total de l'établissement. Ce total ne compte qu'une fois par
  établissement, avec la plus grande probabilité de panne de ses sites touchés.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from cascadelab.core.model import Node


def patients_affected(
    nodes: Iterable[Node], failure_probability: Mapping[str, float]
) -> dict[str, Any] | None:
    """{exact, au_plus, sites, etablissements_au_plus, annee}, ou None sans chiffres OFSP."""
    exact: dict[str, float] = {}
    au_plus: dict[str, tuple[float, float, str]] = {}  # clé → (p, patients, établissement)
    annee = None
    known = False
    for n in nodes:
        a = n.attrs
        if a.get("ofsp_patients") is None or not a.get("ofsp_cle"):
            continue
        known = True
        annee = annee or a.get("ofsp_annee")
        p = failure_probability.get(n.id, 0.0)
        if p == 0:
            continue
        cle, patients = str(a["ofsp_cle"]), float(a["ofsp_patients"])  # type: ignore[arg-type]
        if a.get("ofsp_patients_exact"):
            exact[cle] = max(exact.get(cle, 0.0), p * patients)
        elif p > au_plus.get(cle, (0.0, 0.0, ""))[0]:
            au_plus[cle] = (p, patients, str(a.get("ofsp_etablissement") or cle))
    if not known:
        return None
    return {
        "exact": round(sum(exact.values()), 1),
        "au_plus": round(sum(p * n for p, n, _ in au_plus.values()), 1),
        "sites": len(exact),
        "etablissements_au_plus": sorted(e for _, _, e in au_plus.values()),
        "annee": annee,
    }


def _entier(x: float) -> str:
    return f"{round(x):,}".replace(",", "'")


def patients_phrase(d: Mapping[str, Any]) -> str:
    """Phrase pour le terminal et le briefing (chiffres de `patients_affected`)."""
    annee = f" {d['annee']}" if d.get("annee") else ""
    txt = f"Patients hospitalisés touchés (espérance, OFSP{annee}) : {_entier(d['exact'])}"
    if d.get("etablissements_au_plus"):
        noms = ", ".join(d["etablissements_au_plus"])
        txt += (
            f", plus au plus {_entier(d['au_plus'])} dans les établissements qui hospitalisent "
            f"sur plusieurs sites ({noms}) : leur total n'est pas publié par site"
        )
    return txt + "."
