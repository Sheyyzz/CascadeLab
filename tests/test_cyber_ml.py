"""Anomalies ML : Isolation Forest sur le conn.log réel du lab (9 déc. 2026)."""

from pathlib import Path

from cascadelab.bridge.anomalies import connexions, detecter, entrainer
from cascadelab.bridge.cibles import charger_cibles

FIX = Path(__file__).parent / "fixtures" / "cyber"


def test_les_connexions_de_l_attaquant_a_l_ihm_sont_anormales():
    normal = connexions((FIX / "conn-normal.log").read_text("utf-8").splitlines())
    apres = connexions((FIX / "conn-apres.log").read_text("utf-8").splitlines())
    appris = entrainer(normal)
    alertes = detecter(appris, apres, charger_cibles())
    ihm = [a for a in alertes if ":8080 " in a.signature]
    attendues = [c for c in apres if c["id.resp_p"] == 8080]
    assert len(ihm) == len(attendues) == 3
    assert all(a.source == "ml" and a.severite == "medium" for a in alertes)
    assert all(a.machine == "scada" and a.cible == "it-communal" for a in ihm)
    # rien de nouveau : aucune alerte
    assert detecter(appris, normal, charger_cibles()) == []
