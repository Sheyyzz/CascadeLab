"""Risque de dépendance d'ordre n : Kotzanikolaou et al. (2013), Stergiopoulos et al. (2016).

Sources :
- Kotzanikolaou, Theoharidou, Gritzalis (2013). *Assessing n-order dependencies
  between critical infrastructures.* Int. J. Critical Infrastructures 9(1/2):93–110.
  https://doi.org/10.1504/IJCIS.2013.051606 — risque d'un chemin et risque cumulé.
- Stergiopoulos, Kotzanikolaou, Theocharidou, Lykou, Gritzalis (2016).
  *Time-based critical infrastructure dependency analysis for large-scale and
  cross-sectoral failures.* IJCIP 12:46–60. https://doi.org/10.1016/j.ijcip.2015.12.002
  — même formules, avec un impact qui évolue dans le temps (éq. 4).

Pour un chemin de cascade Y0 → Y1 → … → Yn (Y0 = site tombé en premier) :

    L_{Y0..Yn}  = ∏_{i=0}^{n-1} L_{Yi,Yi+1}               probabilité du chemin
    R_{Y0..Yn}  = L_{Y0..Yn} · I_{Yn-1,Yn}                 risque d'ordre n   (éq. 1)
    DR_{Y0..Yn} = Σ_{i=1}^{n} R_{Y0..Yi}                   risque cumulé      (éq. 2)

Impact dans le temps (Stergiopoulos 2016, éq. 4), I de 1 à 9, t et T sur l'échelle
de temps de l'article (classes 1 à 10, de 15 min à plus de 4 semaines) :

    lent      I(t) = I^(t/T)
    linéaire  I(t) = I · t / T
    rapide    I(t) = I · log_T(t)
    et I(t) = I pour t ≥ T.

Les profils d'impact (I, et si une source les donne, T et la croissance) sont lus
dans `config/impact.yaml`. Sans croissance renseignée, l'impact est constant :
c'est le modèle statique de Kotzanikolaou et al. (2013).

Convention : t est le temps écoulé depuis la panne de départ, ramené à la classe
de l'article qui le contient (aucune interpolation entre classes).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

# Bornes hautes des classes de temps de l'article, en minutes (classes 1 à 9 ;
# au-delà de 4 semaines : classe 10).
TIME_SCALE_MIN: tuple[float, ...] = (
    15,  # 1 · 15 min
    60,  # 2 · 1 h
    180,  # 3 · 3 h
    720,  # 4 · 12 h
    1440,  # 5 · 24 h
    2880,  # 6 · 48 h
    10080,  # 7 · 1 semaine
    20160,  # 8 · 2 semaines
    40320,  # 9 · 4 semaines
)
TIME_LABELS = ("15min", "1h", "3h", "12h", "24h", "48h", "1sem", "2sem", "4sem", "plus")
GROWTHS = ("lent", "lineaire", "rapide")


def minutes_to_level(minutes: float) -> int:
    """Minutes → classe de temps de l'article (1 à 10) qui contient cette durée."""
    for level, bound in enumerate(TIME_SCALE_MIN, start=1):
        if minutes <= bound:
            return level
    return 10


def label_to_level(label: str | int | float) -> float:
    """« 12h » → 4. Accepte aussi directement un niveau numérique."""
    if isinstance(label, int | float):
        return float(label)
    return float(TIME_LABELS.index(str(label)) + 1)


def impact_at(impact: float, time_to_max: float, growth: str, t: float) -> float:
    """Impact I(t) de Stergiopoulos et al. (2016), t et T sur l'échelle 1–10."""
    if not 1 <= impact <= 9:
        raise ValueError(f"impact hors de [1, 9] : {impact}")
    if growth not in GROWTHS:
        raise ValueError(f"croissance inconnue : {growth!r} (attendu : {', '.join(GROWTHS)})")
    if t <= 0:
        return 0.0
    if t >= time_to_max:
        return float(impact)
    if growth == "lent":
        return float(impact ** (t / time_to_max))
    if growth == "lineaire":
        return float(impact * t / time_to_max)
    # rapide : I · log_T(t). T > t ≥ 1 donc T > 1 et le logarithme est défini.
    return float(impact * max(0.0, math.log(t) / math.log(time_to_max)))


@dataclass(frozen=True)
class ImpactProfile:
    impact: float  # I, de 1 à 9
    growth: str | None = None  # None : impact constant (Kotzanikolaou 2013)
    time_to_max: float | None = None  # T, classe 1–10
    source: str = ""  # d'où vient la valeur (obligatoire dans config/impact.yaml)

    def at_minutes(self, elapsed_min: float) -> float:
        """Impact I(t), t = minutes écoulées depuis la panne de départ."""
        if elapsed_min < 0:
            return 0.0
        if self.growth is None or self.time_to_max is None:
            return float(self.impact)
        return impact_at(self.impact, self.time_to_max, self.growth, minutes_to_level(elapsed_min))


def load_impact_profiles(conf: Mapping[str, Any]) -> dict[str, ImpactProfile]:
    """Lit `config/impact.yaml` : profil par type de site, plus `default`."""

    def make(c: Mapping[str, Any]) -> ImpactProfile:
        t = c.get("time_to_max")
        return ImpactProfile(
            impact=float(c["impact"]),
            growth=c.get("growth"),
            time_to_max=None if t is None else label_to_level(t),
            source=str(c.get("source", "")),
        )

    out = {kind: make(c) for kind, c in (conf.get("kinds") or {}).items()}
    out["default"] = make(conf.get("default") or {"impact": 9})
    return out


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    likelihood: float
    delay_min: float


@dataclass(frozen=True)
class PathRisk:
    path: tuple[str, ...]
    likelihood: float  # L_{Y0..Yn}
    impact: float  # I_{Yn-1,Yn}(t)
    risk: float  # R_{Y0..Yn}
    cumulative_risk: float  # DR_{Y0..Yn}
    arrival_min: float  # somme des délais : instant où la panne atteint le dernier site

    def as_dict(self) -> dict[str, object]:
        return {
            "path": list(self.path),
            "likelihood": round(self.likelihood, 6),
            "impact": round(self.impact, 4),
            "risk": round(self.risk, 4),
            "cumulative_risk": round(self.cumulative_risk, 4),
            "arrival_min": self.arrival_min,
        }


def dependency_risk_paths(
    starts: Mapping[str, float],
    edges: Iterable[Edge],
    profile_of: Mapping[str, ImpactProfile],
    at_min: float,
    max_depth: int = 6,
) -> list[PathRisk]:
    """Tous les chemins simples partant des sites tombés, avec R et DR à l'instant `at_min`.

    `starts` donne, pour chaque site tombé en premier, l'instant de sa panne (min).
    L'impact est évalué à `at_min`, soit t = at_min − instant de la panne de départ.

    Chaque préfixe d'un chemin est aussi un chemin (Y0→Y1, Y0→Y1→Y2…), comme
    dans l'article. `profile_of` donne le profil d'impact de chaque site.
    """
    out_edges: dict[str, list[Edge]] = {}
    for e in edges:
        out_edges.setdefault(e.source, []).append(e)

    results: list[PathRisk] = []

    def walk(path: list[str], lik: float, arrival: float, dr: float, t0: float) -> None:
        if len(path) > max_depth:
            return
        for e in out_edges.get(path[-1], []):
            if e.target in path:  # chemins simples seulement
                continue
            new_lik = lik * e.likelihood
            new_arrival = arrival + e.delay_min
            i_t = profile_of[e.target].at_minutes(at_min - t0)
            r = new_lik * i_t  # éq. 1
            new_dr = dr + r  # éq. 2
            new_path = [*path, e.target]
            results.append(PathRisk(tuple(new_path), new_lik, i_t, r, new_dr, new_arrival))
            walk(new_path, new_lik, new_arrival, new_dr, t0)

    for s, t0 in starts.items():
        walk([s], 1.0, float(t0), 0.0, float(t0))
    results.sort(key=lambda p: (-p.cumulative_risk, p.path))
    return results
