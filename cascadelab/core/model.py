"""Types de base du graphe de la ville et des simulations.

Vocabulaire repris de Rinaldi, Peerenboom et Kelly (2001), voir `docs/adr/0005`.
"""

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

    PHYSIQUE = "physique"  # la cible a besoin d'un flux matériel de la source (électricité, eau)
    CYBER = "cyber"  # la cible a besoin d'informations de la source (télécoms, SCADA, IT)
    GEOGRAPHIQUE = "geographique"  # simple proximité : l'état de l'une n'agit PAS sur l'autre
    LOGIQUE = "logique"  # tout autre mécanisme : procédures, organisation, marché


class DependencyEffect(StrEnum):
    """Ce que la panne de la source fait à la cible."""

    PANNE = "panne"  # cascade : la cible tombe à son tour
    ESCALADE = "escalade"  # la cible ne tombe pas, mais sa réparation est retardée


class FailureMode(StrEnum):
    """Les 3 types de pannes de Rinaldi et al. (2001)."""

    INITIALE = "initiale"  # la panne de départ d'un scénario
    CASCADE = "cascade"  # causée par la panne d'un site dont il dépend
    CAUSE_COMMUNE = "cause_commune"  # plusieurs sites touchés en même temps par un événement local
    # L'escalade n'est pas une panne : elle allonge la réparation d'une panne existante.


class OperatingState(StrEnum):
    """États de fonctionnement : un site ne dépend pas des mêmes choses selon l'état.

    Étape 1 : seul NORMAL est simulé. CRISE et REPARATION servent aux étapes suivantes
    (ex. besoin des routes pour amener les équipes de réparation).
    """

    NORMAL = "normal"
    CRISE = "crise"
    REPARATION = "reparation"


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

    Une interdépendance (dans les deux sens) s'écrit avec deux arêtes.

    Les dépendances sont **estimées** par des règles (`config/dependency_rules.yaml`),
    jamais saisies à la main. `rule` garde la trace de la règle qui l'a créée.

    Le couplage (serré ou lâche) se traduit par `probability` et `delay_min` :
    serré = probabilité forte et délai court, lâche = l'inverse (réserves, secours).
    """

    source: str
    target: str
    type: DependencyType
    effect: DependencyEffect = DependencyEffect.PANNE
    probability: float = 1.0  # probabilité que l'effet se produise
    delay_min: float = 0.0  # PANNE : délai avant la panne · ESCALADE : réparation allongée de…
    states: tuple[OperatingState, ...] = (OperatingState.NORMAL,)
    rule: str | None = None
    estimated: bool = True
    # Confiance dans l'existence du lien, entre 0 et 1. None tant qu'aucune méthode
    # publiée n'est retenue (voir docs/liens-automatiques.md).
    confidence: float | None = None
    # Redondance (Mühlhofer et al. 2023) : les arêtes vers une même cible qui partagent
    # un `group` forment un seul besoin. La cible tombe quand moins de `min_sources`
    # sources du groupe sont en marche : f_j = min(f_j, 1[Σ f_i ≥ θ_j]), θ_j = min_sources.
    # Sans groupe, chaque arête agit seule.
    group: str | None = None
    min_sources: int = 1

    def __post_init__(self) -> None:
        if not 0.0 <= self.probability <= 1.0:
            raise ValueError(f"probabilité hors de [0, 1] : {self.probability}")
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confiance hors de [0, 1] : {self.confidence}")
        if self.min_sources < 1:
            raise ValueError(f"min_sources doit valoir au moins 1 : {self.min_sources}")
        if self.type is DependencyType.GEOGRAPHIQUE and self.effect is DependencyEffect.PANNE:
            raise ValueError(
                "Une dépendance géographique ne propage pas de panne (Rinaldi 2001) : "
                "modéliser l'événement commun avec un `LocalEvent` dans le scénario."
            )


@dataclass(frozen=True)
class Failure:
    """Panne initiale : un nœud tombe à un instant donné."""

    node_id: str
    at_min: float = 0.0
    cause: str = "inconnue"  # ex. "panne", "attaque:station-pompage-modbus"
    # Durée avant la remise en service du site. None = inconnue : le site reste en
    # panne jusqu'à l'horizon. Valeur du scénario, ou durée publiée par défaut
    # (config/reparation.yaml) ; `duration_source` dit laquelle.
    duration_min: float | None = None
    duration_source: str | None = None

    def __post_init__(self) -> None:
        if self.duration_min is not None and self.duration_min < 0:
            raise ValueError(f"durée de panne négative : {self.duration_min}")


@dataclass(frozen=True)
class LocalEvent:
    """Événement local (incendie, inondation…) : panne à cause commune.

    Tous les sites dans le rayon peuvent tomber **en même temps**, chacun avec la
    probabilité donnée, sans qu'aucun ne fasse tomber l'autre.
    """

    kind: str  # ex. "incendie", "inondation", "glissement"
    lon: float
    lat: float
    radius_m: float
    at_min: float = 0.0
    probability: float = 1.0
    layers: tuple[Layer, ...] | None = None  # None = toutes les couches
    # Durée de panne des sites touchés, choisie dans le scénario. None = inconnue.
    duration_min: float | None = None


@dataclass(frozen=True)
class Scenario:
    """Ce qu'on simule. Chargé depuis `scenarios/*.yaml` ou envoyé par le bridge."""

    name: str
    city: str
    failures: tuple[Failure, ...] = ()
    events: tuple[LocalEvent, ...] = ()
    n_runs: int = 1000
    horizon_min: float = 24 * 60
    seed: int | None = None
    state: OperatingState = OperatingState.NORMAL

    def __post_init__(self) -> None:
        if not self.failures and not self.events:
            raise ValueError("Un scénario a besoin d'au moins une panne ou un événement local.")


@dataclass
class Impact:
    """Résultat commun au Monte-Carlo et au GNN (mêmes champs, comparables)."""

    scenario: str
    failure_probability: dict[str, float]  # nœud -> probabilité d'être en panne
    failure_mode: dict[str, FailureMode] = field(default_factory=dict)  # mode le plus fréquent
    people_affected: float | None = None
    model: str = ""  # "monte_carlo" ou "gnn"
    runtime_ms: float | None = None
    # Ajouts de l'étape 1 (optionnels : le GNN peut les laisser vides)
    confidence_95: dict[str, tuple[float, float]] = field(default_factory=dict)  # Wilson
    time_to_failure_min: dict[str, float] = field(default_factory=dict)  # médiane si panne
    risk_paths: list[dict[str, object]] = field(default_factory=list)  # Stergiopoulos 2016
    n_runs: int | None = None
    seed: int | None = None
    # sites déjà hors service avant le scénario (groupe avec moins de sources que θ)
    out_of_service_at_start: list[str] = field(default_factory=list)
    # Remise en service (durées de panne, docs/moteur.md § 3) : instant médian du
    # retour, sur les tirages où le site tombe puis revient avant l'horizon, et part
    # de ces tirages parmi ceux où il tombe.
    restored_at_min: dict[str, float] = field(default_factory=dict)
    restored_share: dict[str, float] = field(default_factory=dict)
