"""Alertes du lab (sorties réelles de Suricata et Wazuh, 9 déc. 2026)."""

from pathlib import Path

from cascadelab.bridge.alertes import compromises, depuis_suricata, depuis_wazuh
from cascadelab.bridge.cibles import charger_cibles

FIX = Path(__file__).parent / "fixtures" / "cyber"


def _lignes(nom):
    return (FIX / nom).read_text(encoding="utf-8").splitlines()


def test_suricata():
    cibles = charger_cibles()
    a = depuis_suricata(_lignes("eve.json"), cibles)
    ecritures = [x for x in a if x.severite == "high"]
    assert {x.machine for x in ecritures} == {"plc-pompage", "rtu-poste"}
    assert {x.cible for x in ecritures} == {"station-pompage-modbus", "poste-electrique-modbus"}
    assert all(x.technique == "T0855" for x in ecritures)
    injection = [x for x in a if "AML.T0051" in x.signature]
    assert injection and injection[0].technique == "AML.T0051"
    assert injection[0].cible == "it-communal" and injection[0].severite == "medium"


def test_wazuh():
    cibles = charger_cibles()
    a = depuis_wazuh(_lignes("wazuh-alerts.json"), cibles)
    assert len(a) == 4  # la règle 554 (hors lab) est ignorée
    chiffrement = [x for x in a if x.severite == "high"]
    assert len(chiffrement) == 2  # faux chiffrement sur poste-it et poste-hopital
    assert {x.machine for x in chiffrement} == {"poste-it", "poste-hopital"}
    assert all(x.technique == "T1486" for x in chiffrement)
    commandes = [x for x in a if x.machine == "scada"]
    assert len(commandes) == 2 and all(x.severite == "medium" for x in commandes)


def test_compromises():
    cibles = charger_cibles()
    a = depuis_suricata(_lignes("eve.json"), cibles) + depuis_wazuh(
        _lignes("wazuh-alerts.json"), cibles
    )
    c = compromises(a, cibles)
    assert set(c) == {
        "it-communal",
        "station-pompage-modbus",
        "poste-electrique-modbus",
        "hopital-rancongiciel",
    }
    assert c["it-communal"][0].source == "wazuh"
    assert compromises([x for x in a if x.severite != "high"], cibles) == {}
