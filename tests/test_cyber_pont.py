"""Pont cyber range → graphe : les cibles compromises font tomber leurs nœuds."""

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

import cascadelab.cli_cyber as cyber
from cascadelab.bridge.alertes import depuis_suricata, depuis_wazuh
from cascadelab.bridge.cibles import charger_cibles
from cascadelab.cli import app

FIX = Path(__file__).parent / "fixtures"


def test_attaque_dans_le_lab_declenche_la_cascade(tmp_path, monkeypatch):
    raw = tmp_path / "raw" / "lausanne" / "demo" / "osm"
    raw.mkdir(parents=True)
    for f in (FIX / "osm").glob("*.json"):
        shutil.copy(f, raw / f.name)
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    runner = CliRunner()
    assert runner.invoke(app, ["fetch", "--offline"]).exit_code == 0
    assert runner.invoke(app, ["liens"]).exit_code == 0

    cibles = charger_cibles()
    lignes = lambda n: (FIX / "cyber" / n).read_text("utf-8").splitlines()  # noqa: E731
    alertes = depuis_suricata(lignes("eve.json"), cibles) + depuis_wazuh(
        lignes("wazuh-alerts.json"), cibles
    )
    sorties = tmp_path / "sorties"
    (sorties / "etat").mkdir(parents=True)
    monkeypatch.setattr(cyber, "SORTIES", sorties)
    monkeypatch.setattr(cyber, "collecter_alertes", lambda: alertes)

    result = runner.invoke(app, ["cyber", "pont"])
    assert result.exit_code == 0, result.output
    dossier = tmp_path / "processed" / "lausanne" / "demo"
    etat = json.loads((dossier / "cyber.json").read_text("utf-8"))
    par_id = {c["id"]: c for c in etat["cibles"]}
    assert all(c["compromise"] for c in par_id.values())
    assert par_id["it-communal"]["noeuds"] == []
    poste = par_id["poste-electrique-modbus"]["noeuds"]
    assert len(poste) == 1 and poste[0]["kind"] == "substation"
    # Le rançongiciel sur l'hôpital (alerte Wazuh poste-hopital) fait tomber un hôpital.
    hopital = par_id["hopital-rancongiciel"]["noeuds"]
    assert len(hopital) == 1 and hopital[0]["kind"] == "hospital"
    assert etat["scenario"] == "cyber-attaque"

    sim = json.loads((dossier / "simulation.json").read_text("utf-8"))
    assert sim["scenario"] == "cyber-attaque"
    assert poste[0]["id"] in sim["initial"]
    assert any(s["mode"] == "cascade" for s in sim["sites"].values())
