"""Carte locale : métadonnées de zone, serveur limité et commande `cascadelab map`."""

import http.client
import json
import shutil
import threading
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cascadelab.api.local_server import default_routes, make_server, resolve_route
from cascadelab.cli import app
from cascadelab.core.config import ROOT, load_city
from cascadelab.pipeline.run import fetch_city

FIXTURES = Path(__file__).parent / "fixtures" / "osm"


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """Données traitées produites hors ligne à partir des réponses Overpass fictives."""
    raw = tmp_path / "raw" / "lausanne" / "demo" / "osm"
    raw.mkdir(parents=True)
    for f in FIXTURES.glob("*.json"):
        shutil.copy(f, raw / f.name)
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    fetch_city(load_city("lausanne"), "demo", offline=True)
    return tmp_path


@pytest.fixture
def server(data_dir):
    srv = make_server(default_routes(data_dir), port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def get(srv, path: str) -> tuple[int, dict[str, str], bytes]:
    """Requête brute (chemin envoyé tel quel) ; en-têtes en minuscules."""
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    conn.request("GET", path)
    resp = conn.getresponse()
    body = resp.read()
    conn.close()
    return resp.status, {k.lower(): v for k, v in resp.getheaders()}, body


def test_geojson_contient_ville_et_zone(data_dir):
    nodes = data_dir / "processed" / "lausanne" / "demo" / "nodes.geojson"
    meta = json.loads(nodes.read_text(encoding="utf-8"))["metadata"]
    assert meta["city"] == "lausanne" and meta["city_name"] == "Lausanne"
    assert meta["zone"]["slug"] == "demo" and meta["zone"]["radius_m"] == 1500
    lon, lat = meta["zone"]["center"]
    assert 6.6 < lon < 6.7 and 46.5 < lat < 46.55


@pytest.mark.parametrize(
    "path",
    ["/map/", "/map/app.js", "/map/index.html?city=lausanne", "/data/processed/x/y/nodes.geojson"],
)
def test_routes_autorisees(tmp_path, path):
    routes = {"/map/": ROOT / "map", "/data/processed/": tmp_path}
    assert resolve_route(path, routes) is not None


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/pyproject.toml",
        "/data/raw/lausanne/demo/osm/energie.json",
        "/map/../pyproject.toml",
        "/map/%2e%2e/pyproject.toml",
        "/data/processed/../raw/x.json",
        "/map/..%5cpyproject.toml",
        "/map/app.js%00.css",
    ],
)
def test_routes_refusees(tmp_path, path):
    routes = {"/map/": ROOT / "map", "/data/processed/": tmp_path}
    assert resolve_route(path, routes) is None


def test_serveur_sert_la_carte_et_les_donnees(server):
    status, headers, body = get(server, "/map/")
    assert status == 200 and b'id="map"' in body
    assert headers["cache-control"] == "no-store"

    status, headers, _ = get(server, "/map/app.js")
    assert status == 200 and headers["content-type"].startswith("text/javascript")

    status, headers, body = get(server, "/data/processed/lausanne/demo/nodes.geojson")
    assert status == 200 and headers["content-type"] == "application/geo+json"
    assert json.loads(body)["metadata"]["city"] == "lausanne"


def test_racine_redirige_vers_la_carte(server):
    status, headers, _ = get(server, "/")
    assert status == 302 and headers["location"] == "/map/"


@pytest.mark.parametrize(
    "path",
    [
        "/data/raw/lausanne/demo/osm/energie.json",  # données brutes jamais servies
        "/data/processed/lausanne/demo/",  # pas de liste de fichiers
        "/data/processed/../raw/lausanne/demo/osm/energie.json",
        "/map/%2e%2e/pyproject.toml",
        "/cascadelab/cli.py",
    ],
)
def test_serveur_refuse_le_reste(server, path):
    status, _, body = get(server, path)
    assert status == 404
    assert b"energie" not in body and b"[project]" not in body


def test_cli_map_sans_donnees(tmp_path, monkeypatch):
    monkeypatch.setenv("CASCADELAB_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(app, ["map", "--city", "lausanne", "--sans-ouvrir"])
    assert result.exit_code == 1
    assert "cascadelab fetch --city lausanne" in result.output
