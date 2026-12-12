"""Choix de la ville depuis la carte (api/villes.py)."""

import time

import pytest
import yaml

from cascadelab.api import villes


def test_slug():
    assert villes.slug_of("Genève") == "geneve"
    assert villes.slug_of("La Chaux-de-Fonds") == "la-chaux-de-fonds"
    assert villes.slug_of("Biel/Bienne") == "biel-bienne"


def test_recherche_des_communes(monkeypatch):
    reponse = {
        "results": [
            {"attrs": {"featureId": "6621", "label": "<b>Genève (GE)</b>"}},
            {"attrs": {"featureId": "6621", "label": "<b>Genf (GE)</b>"}},
            {"attrs": {"featureId": "6748", "label": "<b>Les Genevez (JU)</b>"}},
        ]
    }
    monkeypatch.setattr(villes, "_get", lambda url, params: reponse)
    assert villes.chercher("gen") == [
        {"bfs": 6621, "label": "Genève (GE)"},
        {"bfs": 6748, "label": "Les Genevez (JU)"},
    ]
    assert villes.chercher("g") == []  # trop court : pas de requête


def test_recherche_injoignable(monkeypatch):
    def coupe(url, params):
        raise OSError("réseau coupé")

    monkeypatch.setattr(villes, "_get", coupe)
    with pytest.raises(ValueError, match="injoignable"):
        villes.chercher("geneve")


def test_fichier_de_ville_ecrit(tmp_path, monkeypatch):
    monkeypatch.setattr(villes, "CITIES_DIR", tmp_path)
    monkeypatch.setattr(villes, "commune", lambda bfs: "Zürich")
    assert villes.ecrire_ville(261) == "zurich"
    conf = yaml.safe_load((tmp_path / "zurich.yaml").read_text("utf-8"))
    assert conf == {
        "name": "Zürich",
        "slug": "zurich",
        "osm_area": {"name": "Zürich", "admin_level": 8},
    }


def test_preparation_en_arriere_plan(monkeypatch, caplog):
    caplog.set_level("INFO")  # comme `cascadelab map`
    appels = []
    monkeypatch.setattr(villes, "ecrire_ville", lambda bfs: "lausanne")
    monkeypatch.setattr(
        "cascadelab.pipeline.run.fetch_city", lambda conf, z: appels.append(("fetch", z))
    )
    monkeypatch.setattr(
        "cascadelab.pipeline.run.link_city", lambda conf, z: appels.append(("liens", z))
    )
    monkeypatch.setattr(
        "cascadelab.graph.build.build_graph", lambda conf, z: appels.append(("build", z))
    )
    p = villes.Preparation()
    assert p.lancer(5586)["etat"] == "en cours"
    for _ in range(500):  # premier import du graphe (pyarrow) : parfois > 2 s
        if p.etat()["etat"] != "en cours":
            break
        time.sleep(0.02)
    e = p.etat()
    assert e["etat"] == "prête" and e["city"] == "lausanne" and e["zone"] == "ville"
    assert appels == [("fetch", "ville"), ("liens", "ville"), ("build", "ville")]
    assert e["debut"] > 0 and "terminée" in e["detail"]  # journal recopié pour la carte


def test_preparation_en_erreur(monkeypatch):
    def echec(bfs):
        raise ValueError("Contour de la commune introuvable")

    monkeypatch.setattr(villes, "ecrire_ville", echec)
    p = villes.Preparation()
    p.lancer(1)
    for _ in range(500):  # premier import du graphe (pyarrow) : parfois > 2 s
        if p.etat()["etat"] != "en cours":
            break
        time.sleep(0.02)
    e = p.etat()
    assert e["etat"] == "erreur" and e["etape"] == 0
    assert e["message"] == (
        "Nom officiel de la commune (swisstopo) : Contour de la commune introuvable"
    )


def test_actions_du_serveur(tmp_path):
    import http.client
    import json
    import threading

    from cascadelab.api.local_server import default_routes, make_server

    srv = make_server(
        default_routes(tmp_path), port=0, extra={"/api/ville/etat": lambda b: {"etat": "libre"}}
    )
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json", "Host": f"127.0.0.1:{port}"}
    conn.request("POST", "/api/ville/etat", body=b"{}", headers=headers)
    resp = conn.getresponse()
    assert resp.status == 200 and json.loads(resp.read()) == {"etat": "libre"}
    conn.close()
    srv.shutdown()
    srv.server_close()


def test_reponse_swisstopo_pas_json(monkeypatch):
    import io

    monkeypatch.setattr(
        villes.urllib.request, "urlopen", lambda req, timeout: io.BytesIO(b"<html>503</html>")
    )
    with pytest.raises(ValueError, match="pas du JSON|autre chose que du JSON"):
        villes.chercher("geneve")


def test_overpass_html_puis_serveur_de_secours(monkeypatch):
    from cascadelab.pipeline.sources import osm

    reponses = {"https://a": b"<html>rate_limited</html>", "https://b": b'{"elements": []}'}
    monkeypatch.setattr(osm, "_post", lambda url, *a: reponses[url])
    assert osm._post_any(["https://a", "https://b"], "q", "ua", 1, 0) == b'{"elements": []}'
    with pytest.raises(ValueError, match="autre chose que du JSON"):
        osm._post_any(["https://a"], "q", "ua", 1, 0)


def test_dossier_de_donnees_sans_accent():
    from cascadelab.core.config import load_city
    from cascadelab.pipeline.run import city_slug

    # « Genève » affiché, données dans data/processed/geneve/ (la carte cherche ce nom)
    conf = load_city("geneve")
    assert conf["name"] == "Genève" and city_slug(conf) == "geneve"
