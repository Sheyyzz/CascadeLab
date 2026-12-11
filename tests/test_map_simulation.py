"""Le dernier run est exporté pour la carte (data/processed/<ville>/<zone>/simulation.json)."""

import json
import shutil
from pathlib import Path

import yaml
from typer.testing import CliRunner

from cascadelab.cli import app

FIXTURES = Path(__file__).parent / "fixtures" / "osm"


def _prepare(tmp_path, monkeypatch):
    raw = tmp_path / "raw" / "lausanne" / "demo" / "osm"
    raw.mkdir(parents=True)
    for f in FIXTURES.glob("*.json"):
        shutil.copy(f, raw / f.name)
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    runner = CliRunner()
    assert runner.invoke(app, ["fetch", "--offline"]).exit_code == 0
    assert runner.invoke(app, ["liens"]).exit_code == 0
    return runner, tmp_path / "processed" / "lausanne" / "demo"


def _scenario(tmp_path, select):
    sc = {
        "name": "test-carte",
        "city": "lausanne",
        "failures": [{"select": select, "at_min": 0}],
        "n_runs": 50,
        "seed": 1,
    }
    path = tmp_path / "sc.yaml"
    path.write_text(yaml.safe_dump(sc), encoding="utf-8")
    return path


def test_simulate_exporte_le_run_pour_la_carte(tmp_path, monkeypatch):
    runner, folder = _prepare(tmp_path, monkeypatch)
    # tous les postes tombent : avec le N-1, les cliniques tombent aussi
    sc = _scenario(tmp_path, {"layer": "energie", "kind": "substation", "pick": "all"})
    result = runner.invoke(app, ["simulate", str(sc)])
    assert result.exit_code == 0, result.output
    sim = json.loads((folder / "simulation.json").read_text(encoding="utf-8"))
    assert sim["scenario"] == "test-carte" and sim["n_runs"] == 50
    assert set(sim["initial"]) >= {"osm:node/1", "osm:way/2"}
    assert sim["sites"]["osm:node/12"]["p"] == 1.0  # clinique fictive (fixture sans postes OFEN)
    assert sim["sites"]["osm:node/12"]["mode"] == "cascade"
    # liens de la cascade : mêmes identifiants que dependencies.geojson
    deps = json.loads((folder / "dependencies.geojson").read_text(encoding="utf-8"))
    ids = {f["id"] for f in deps["features"]}
    assert sim["links"] and set(sim["links"]) <= ids
    assert all(not lid.endswith("->osm:node/1") for lid in sim["links"])  # panne de départ


def test_une_clinique_en_n_tombe_avec_son_poste_le_plus_proche(tmp_path, monkeypatch):
    runner, folder = _prepare(tmp_path, monkeypatch)
    sc = _scenario(tmp_path, {"id": "osm:node/1"})
    assert runner.invoke(app, ["simulate", str(sc)]).exit_code == 0
    sim = json.loads((folder / "simulation.json").read_text(encoding="utf-8"))
    # simple raccordement (N) : un seul poste, pas de secours
    assert sim["sites"]["osm:node/12"]["mode"] == "cascade"


def test_simulation_perimee_effacee_par_fetch_et_liens(tmp_path, monkeypatch):
    runner, folder = _prepare(tmp_path, monkeypatch)
    sc = _scenario(tmp_path, {"layer": "energie", "kind": "substation", "pick": "all"})
    assert runner.invoke(app, ["simulate", str(sc)]).exit_code == 0
    assert (folder / "simulation.json").exists()
    assert runner.invoke(app, ["liens"]).exit_code == 0
    assert not (folder / "simulation.json").exists()


def _post(srv, body, host=None, origin=None, ctype="application/json"):
    import http.client

    port = srv.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    data = json.dumps(body).encode()
    headers = {"Content-Type": ctype, "Host": host or f"127.0.0.1:{port}"}
    if origin:
        headers["Origin"] = origin
    conn.request("POST", "/api/simulate", body=data, headers=headers)
    resp = conn.getresponse()
    out = resp.status, resp.read()
    conn.close()
    return out


def _serve(data_dir, simulate):
    import threading

    from cascadelab.api.local_server import default_routes, make_server

    srv = make_server(default_routes(data_dir), port=0, simulate=simulate)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_bouton_lancer_de_la_carte(tmp_path, monkeypatch):
    """L'onglet Scénario lance le moteur comme `cascadelab simulate`."""
    from cascadelab.core.config import load_city
    from cascadelab.engine.lancer import run_scenario, scenario_from_map
    from cascadelab.graph.build import load_graph

    runner, folder = _prepare(tmp_path, monkeypatch)
    assert runner.invoke(app, ["build"]).exit_code == 0
    conf = load_city("lausanne")

    def lancer(body):
        res = run_scenario(scenario_from_map(body), conf, "demo", load_graph(conf, "demo"))
        return {"run_id": res.record.run_id}

    srv = _serve(tmp_path, lancer)
    port = srv.server_address[1]
    try:
        body = {
            "name": "carte panne/../x",
            "failures": [{"select": {"id": "osm:node/1"}, "at_min": 0}],
            "n_runs": 20,
            "seed": 1,
        }
        status, out = _post(srv, body, origin=f"http://127.0.0.1:{port}")
        assert status == 200, out
        sim = json.loads((folder / "simulation.json").read_text(encoding="utf-8"))
        assert sim["initial"] == ["osm:node/1"] and sim["n_runs"] == 20
        assert sim["scenario"] == "carte-panne-x"  # nom nettoyé (sert de nom de fichier)
        # erreurs du scénario : 400 avec le message
        status, out = _post(srv, {"failures": [{"select": {"id": "absent"}}]})
        assert status == 400 and "absent" in json.loads(out)["erreur"]
        assert _post(srv, {"n_runs": 5})[0] == 400  # ni panne ni événement
        assert _post(srv, {**body, "n_runs": 10**6})[0] == 400
        # une autre page web ne peut pas lancer le moteur
        assert _post(srv, body, origin="https://exemple.org")[0] == 403
        assert _post(srv, body, host="exemple.org")[0] == 403
        assert _post(srv, body, ctype="text/plain")[0] == 415
    finally:
        srv.shutdown()
        srv.server_close()


def test_sans_moteur_pas_de_post(tmp_path):
    srv = _serve(tmp_path, None)
    try:
        assert _post(srv, {"failures": []})[0] == 404
    finally:
        srv.shutdown()
        srv.server_close()


def test_couches_masquees_hors_du_calcul(tmp_path, monkeypatch):
    """Option « Ignorer les couches masquées » : les sites masqués ne comptent plus."""
    from cascadelab.core.config import load_city
    from cascadelab.engine.lancer import exclure_from_map, run_scenario, scenario_from_map
    from cascadelab.graph.build import load_graph

    runner, folder = _prepare(tmp_path, monkeypatch)
    assert runner.invoke(app, ["build"]).exit_code == 0
    conf = load_city("lausanne")
    g = load_graph(conf, "demo")
    body = {"failures": [{"select": {"id": "osm:node/1"}, "at_min": 0}], "n_runs": 20, "seed": 1}

    def lancer(extra):
        b = {**body, "name": "t" + "-".join(extra.get("exclure", [])), **extra}
        run_scenario(scenario_from_map(b), conf, "demo", g, exclure=exclure_from_map(b))
        return json.loads((folder / "simulation.json").read_text(encoding="utf-8"))

    assert "osm:node/12" in lancer({})["sites"]  # la clinique tombe avec son poste
    sim = lancer({"exclure": ["clinic"]})
    assert "osm:node/12" not in sim["sites"]
    assert sim["exclus"] == {"couches": ["clinic"], "sites": 1}
    assert not any(lid.endswith("->osm:node/12") for lid in sim["links"])
    # liens masqués : la panne ne se propage plus
    sim = lancer({"exclure": ["liens"]})
    assert set(sim["sites"]) == {"osm:node/1"} and sim["links"] == []
    # site d'origine masqué : refusé avec un message clair
    import pytest

    with pytest.raises(ValueError, match="couche masquée"):
        lancer({"exclure": ["substation"]})
    with pytest.raises(ValueError):
        exclure_from_map({"exclure": "clinic"})
    # le briefing le dit
    lancer({"exclure": ["clinic"], "name": "briefing"})
    b = json.loads((folder / "briefing.json").read_text(encoding="utf-8"))
    assert "couches masquées" in json.dumps(b, ensure_ascii=False)
