"""Types de base du graphe de la ville et des simulations."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Layer(StrEnum):
    """Couches d'infrastructure (voir « Sources de données » dans le plan)."""

    ENERGIE = "energie"
    EAU = "eau"
    TELECOMS = "telecoms"
    SANTE_SECOURS = "sante_secours"
    TRANSPORTS = "transports"
    POPULATION = "population"
    IT = "it"  # systèmes informatiques, reliés au cyber range


class DependencyType(StrEnum):
    """Les 4 types de dépendances de Rinaldi et al. (2001)."""

    PHYSIQUE = "physique"  # un flux matériel : électricité, eau
    CYBER = "cyber"  # un flux d'information : télécoms, SCADA, IT
    GEOGRAPHIQUE = "geographique"  # même emplacement, même événement local
    LOGIQUE = "logique"  # tout le reste : procédures, organisation, marché


@dataclass(frozen=True)
class Node:
    """Un site d'infrastructure (poste électrique, réservoir, hôpital, antenne…)."""

    id: str
    layer: Layer
    kind: str  # type de site, ex. "substation", "hospital", "water_pumping"
    lon: float
    lat: float
    name: str | None = None
    source: str | None = None  # plugin de source qui l'a produit, ex. "osm"
    attrs: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Dependency:
    """Arête orientée : `target` dépend de `source`.

    Les dépendances sont **estimées** par des règles (`config/dependency_rules.yaml`),
    jamais saisies à la main. `rule` garde la trace de la règle qui l'a créée.
    """

    source: str
    target: str
    type: DependencyType
    probability: float = 1.0  # probabilité que la panne se propage
    delay_min: float = 0.0  # délai avant propagation, en minutes (Stergiopoulos 2016)
    rule: str | None = None
    estimated: bool = True


@dataclass(frozen=True)
class Failure:
    """Panne initiale : un nœud tombe à un instant donné."""

    node_id: str
    at_min: float = 0.0
    cause: str = "inconnue"  # ex. "panne", "attaque:station-pompage-modbus"


@dataclass(frozen=True)
class Scenario:
    """Ce qu'on simule. Chargé depuis `scenarios/*.yaml` ou envoyé par le bridge."""

    name: str
    city: str
    failures: tuple[Failure, ...]
    n_runs: int = 1000
    horizon_min: float = 24 * 60
    seed: int | None = None


@dataclass
class Impact:
    """Résultat commun au Monte-Carlo et au GNN (mêmes champs, comparables)."""

    scenario: str
    failure_probability: dict[str, float]  # nœud -> probabilité d'être en panne
    people_affected: float | None = None
    model: str = ""  # "monte_carlo" ou "gnn"
    runtime_ms: float | None = None
