"""Patients hospitalisés touchés : exact, « au plus », un site compté une fois."""

from cascadelab.core.model import Layer, Node
from cascadelab.engine.patients import patients_affected, patients_phrase


def _site(id_, cle, patients, exact, etab="E"):
    attrs = {
        "ofsp_patients": patients,
        "ofsp_patients_exact": exact,
        "ofsp_cle": cle,
        "ofsp_etablissement": etab,
        "ofsp_annee": 2023,
    }
    return Node(id_, Layer.SANTE_SECOURS, "hospital", 6.0, 46.0, id_, "osm", attrs)


def test_exact_et_au_plus():
    nodes = [
        _site("a", "Clinique · Clinique", 60, True, "Clinique"),
        _site("a2", "Clinique · Clinique", 60, True, "Clinique"),  # même site, 2 bâtiments
        _site("b", "CHUV", 1000, False, "CHUV"),
        _site("c", "CHUV", 1000, False, "CHUV"),  # autre site du même établissement
        _site("d", "Loin · Loin", 50, True, "Loin"),  # pas touché
        Node("e", Layer.SANTE_SECOURS, "clinic", 6.0, 46.0, "Sans chiffres", "osm"),
    ]
    p = {"a": 0.5, "a2": 1.0, "b": 0.25, "c": 0.5, "e": 1.0}
    out = patients_affected(nodes, p)
    assert out == {
        "exact": 60.0,  # site compté une fois, plus grande probabilité
        "au_plus": 500.0,  # total du CHUV une fois, à p = 0,5
        "sites": 1,
        "etablissements_au_plus": ["CHUV"],
        "annee": 2023,
    }
    phrase = patients_phrase(out)
    assert phrase.startswith("Patients hospitalisés touchés (espérance, OFSP 2023) : 60, plus")
    assert "au plus 500" in phrase and "CHUV" in phrase


def test_sans_chiffres_ofsp():
    node = Node("x", Layer.SANTE_SECOURS, "hospital", 6.0, 46.0, "H", "osm")
    assert patients_affected([node], {"x": 1.0}) is None
    out = patients_affected([_site("a", "A · A", 10, True)], {})
    assert out is not None and out["exact"] == 0
    assert patients_phrase(out) == "Patients hospitalisés touchés (espérance, OFSP 2023) : 0."
