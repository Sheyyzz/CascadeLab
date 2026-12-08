"""Le modèle suit la typologie de Rinaldi et al. (2001), voir docs/adr/0005."""

import pytest

from cascadelab.core import (
    Dependency,
    DependencyEffect,
    DependencyType,
    Failure,
    LocalEvent,
    OperatingState,
    Scenario,
)


def test_dependance_geographique_ne_propage_pas_de_panne():
    with pytest.raises(ValueError, match="géographique"):
        Dependency("a", "b", DependencyType.GEOGRAPHIQUE)


def test_dependance_geographique_autorisee_en_escalade():
    dep = Dependency("a", "b", DependencyType.GEOGRAPHIQUE, effect=DependencyEffect.ESCALADE)
    assert dep.effect is DependencyEffect.ESCALADE


def test_probabilite_bornee():
    with pytest.raises(ValueError):
        Dependency("a", "b", DependencyType.PHYSIQUE, probability=1.5)


def test_dependance_par_defaut_cascade_en_etat_normal():
    dep = Dependency("poste", "hopital", DependencyType.PHYSIQUE)
    assert dep.effect is DependencyEffect.PANNE
    assert dep.states == (OperatingState.NORMAL,)
    assert dep.estimated


def test_scenario_cause_commune_sans_panne_initiale():
    sc = Scenario(
        name="incendie",
        city="lausanne",
        events=(LocalEvent(kind="incendie", lon=6.64, lat=46.52, radius_m=150),),
    )
    assert sc.events and not sc.failures


def test_scenario_vide_refuse():
    with pytest.raises(ValueError):
        Scenario(name="vide", city="lausanne")


def test_scenario_avec_panne_initiale():
    sc = Scenario(name="panne", city="lausanne", failures=(Failure("poste-1"),))
    assert sc.state is OperatingState.NORMAL
