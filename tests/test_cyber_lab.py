"""Lab du cyber range : Modbus minimal, cibles et compose cohérents."""

import asyncio
import sys
import threading
import time

import yaml

from cascadelab.bridge.cibles import LAB, charger_cibles, cible_de
from cascadelab.core.config import ROOT

sys.path.insert(0, str(LAB / "_commun"))
import modbus  # noqa: E402


def test_modbus_aller_retour():
    mem = modbus.Memoire()
    mem.bobines[0] = True
    mem.registres[:2] = [120, 80]
    port = 15020
    boucle = asyncio.new_event_loop()
    threading.Thread(
        target=boucle.run_until_complete, args=(modbus.servir(mem, port),), daemon=True
    ).start()
    for _ in range(50):
        try:
            assert modbus.lire_bobines("127.0.0.1", 0, 1, port) == [True]
            break
        except OSError:
            time.sleep(0.05)
    assert modbus.lire_registres("127.0.0.1", 0, 2, port) == [120, 80]
    modbus.ecrire_bobine("127.0.0.1", 0, False, port)
    assert mem.bobines[0] is False
    try:
        modbus.lire_registres("127.0.0.1", 100, 2, port)
        raise AssertionError("adresse invalide acceptée")
    except OSError as e:
        assert "exception Modbus 2" in str(e)


def test_cibles_et_compose_coherents():
    compose = yaml.safe_load((ROOT / "cyber-range" / "docker-compose.yml").read_text("utf-8"))
    ips = {
        nom: {r.get("ipv4_address") for r in s["networks"].values()}
        for nom, s in compose["services"].items()
        if isinstance(s.get("networks"), dict)
    }
    cibles = charger_cibles()
    assert {c.id for c in cibles} >= {"it-communal", "station-pompage-modbus"}
    for c in cibles:
        for hote, ip in c.hosts.items():
            assert ip in ips[hote], (c.id, hote)
    assert cible_de("10.20.0.30", cibles).id == "station-pompage-modbus"
    assert cible_de("inconnu", cibles) is None


def test_reseaux_du_lab_internes():
    compose = yaml.safe_load((ROOT / "cyber-range" / "docker-compose.yml").read_text("utf-8"))
    for nom, reseau in compose["networks"].items():
        assert reseau.get("internal") is True or nom == "admin", nom
    for nom, s in compose["services"].items():
        if nom == "caldera":  # seul service sur `admin`, port limité à la machine
            assert all(p.startswith("127.0.0.1:") for p in s["ports"])
        else:
            assert "ports" not in s and "admin" not in s.get("networks", {}), nom


def test_chaine_d_attaque():
    from cascadelab.bridge.attaque import chaine

    etapes = chaine()
    assert len(etapes) == 8
    for e in etapes:
        assert e["technique"]["attack_id"].startswith("T"), e["name"]
        commande = e["platforms"]["linux"]["sh"]["command"]
        assert "\n" not in commande.strip(), f"{e['name']} : Caldera recolle les lignes"
