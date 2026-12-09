"""Durées de panne par défaut, tirées des indices publiés (config/reparation.yaml).

CAIDI = SAIDI / SAIFI : durée moyenne d'une interruption pour un consommateur
touché (IEEE Std 1366-2022 ; UIT 2017, U4SSC, p. 55). En Suisse, SAIDI et SAIFI
sont publiés chaque année par l'ElCom. Voir docs/moteur.md § 3.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


def caidi(saidi_min: float, saifi: float) -> float:
    """CAIDI = SAIDI / SAIFI, en minutes par interruption."""
    if saifi <= 0:
        raise ValueError(f"SAIFI doit être positif : {saifi}")
    return saidi_min / saifi


@dataclass(frozen=True)
class RepairDefault:
    """Durée de panne par défaut pour les sites de certaines couches."""

    layers: frozenset[str]
    duration_min: float
    low_min: float  # fourchette due à l'arrondi des valeurs publiées
    high_min: float
    source: str
    url: str | None = None

    @classmethod
    def from_conf(cls, raw: Mapping[str, Any]) -> RepairDefault:
        for key in ("layers", "saidi_min", "saifi", "source"):
            if key not in raw:
                raise ValueError(f"config/reparation.yaml : champ `{key}` manquant")
        s, f = float(raw["saidi_min"]), float(raw["saifi"])
        ds = float(raw.get("precision_saidi_min", 0.0))
        df = float(raw.get("precision_saifi", 0.0))
        return cls(
            layers=frozenset(str(x) for x in raw["layers"]),
            duration_min=caidi(s, f),
            low_min=caidi(s - ds, f + df),
            high_min=caidi(s + ds, f - df),
            source=str(raw["source"]),
            url=raw.get("url"),
        )

    def label(self) -> str:
        return f"{self.source} : CAIDI = SAIDI / SAIFI"


def load_repair_defaults(conf: Mapping[str, Any], country: str) -> list[RepairDefault]:
    """Durées par défaut du pays (liste vide si le pays n'en a pas)."""
    return [RepairDefault.from_conf(v) for v in (conf.get(country) or {}).values()]


def default_duration(layer: str, defaults: list[RepairDefault]) -> RepairDefault | None:
    for d in defaults:
        if layer in d.layers:
            return d
    return None
