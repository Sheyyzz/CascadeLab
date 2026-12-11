"""Noms de quartier swissNAMES3D (pipeline/sources/swissnames3d.py)."""

import json
import zipfile

from test_quartiers import LIEUX

from cascadelab.core.geo import lv95_to_wgs84
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.sources import swissnames3d
from cascadelab.pipeline.sources.quartiers import name_by_quarter

ENTETE = (
    "UUID;NAME;STATUS;SPRACHCODE;NAMEN_TYP;NAME_UUID;NAMENGRUPPE_UUID;OBJEKTART;"
    "OBJEKTKLASSE_TLM;GEBAEUDENUTZUNG;HOEHE;EINWOHNERKATEGORIE;E;N;Z"
)


def _ligne(nom, objektart, e, n, classe="TLM_SIEDLUNGSNAME_ZENTRUM"):
    debut = f"{{x}};{nom};offiziell;fr;einfacher Name;{{y}};;{objektart};{classe}"
    return f"{debut};k_W;;k_W;{e};{n};500"


def _archive(tmp_path, lignes):
    dest = swissnames3d.path(tmp_path)
    dest.parent.mkdir(parents=True)
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr(swissnames3d.POINTS_FILE, "﻿" + "\r\n".join([ENTETE, *lignes]))
    return tmp_path


def test_lieux_lus_et_filtres(tmp_path):
    shared = _archive(
        tmp_path,
        [
            _ligne("Béthusy", "Quartierteil", 2_538_000, 1_152_500),
            _ligne("Hôpitaux", "Quartier", 2_538_200, 1_152_600),
            _ligne("Gare CFF", "Haltestelle Bahn", 2_538_000, 1_152_500, "TLM_HALTESTELLE"),
            _ligne("Zurich", "Ort", 2_683_000, 1_248_000),  # hors du rectangle
        ],
    )
    places = swissnames3d.load(shared, (6.5, 46.4, 6.8, 46.6))
    assert [(p["name"], p["rank"]) for p in places] == [("Béthusy", 2), ("Hôpitaux", 2)]
    assert swissnames3d.load(tmp_path / "vide", (6.5, 46.4, 6.8, 46.6)) is None


def test_quartier_le_plus_proche_de_la_commune(tmp_path):
    (tmp_path / "quartiers.json").write_text(json.dumps(LIEUX), encoding="utf-8")
    shared = _archive(
        tmp_path / "commun",
        [
            _ligne("Béthusy", "Quartierteil", 2_538_000, 1_152_500),
            _ligne("Chailly", "Quartierteil", 2_540_000, 1_153_000),
            _ligne("Hôpitaux", "Quartier", 2_536_500, 1_152_500),
            _ligne("Prilly-Centre", "Quartierteil", 2_535_300, 1_153_000),
        ],
    )
    places = swissnames3d.load(shared, (6.5, 46.4, 6.8, 46.6))
    lon, lat = lv95_to_wgs84(2_538_060, 1_152_500)
    plon, plat = lv95_to_wgs84(2_535_800, 1_153_000)  # Lausanne, près de Prilly-Centre
    assert lon > 6.60 and plon > 6.60
    nodes = [
        Node(id="osm/a", layer=Layer.ENERGIE, kind="substation", lon=lon, lat=lat),
        Node(id="osm/b", layer=Layer.ENERGIE, kind="substation", lon=plon, lat=plat),
    ]
    out = {n.id: n.attrs for n in name_by_quarter(nodes, tmp_path, places)}
    assert out["osm/a"]["nom"] == "Poste — Béthusy"
    assert out["osm/a"]["code"] == "PST-BET-01"
    # Hôpitaux (quartier, 700 m) bat Prilly-Centre (500 m, autre commune)
    assert out["osm/b"]["nom"] == "Poste — Hôpitaux"


def test_quartier_proche_bat_sous_quartier_lointain(tmp_path):
    """Cas de Berne : un `Quartier` à 150 m passe avant un `Quartierteil` à 2,4 km."""
    (tmp_path / "quartiers.json").write_text(json.dumps(LIEUX), encoding="utf-8")
    shared = _archive(
        tmp_path / "commun",
        [
            _ligne("Waldau", "Quartierteil", 2_540_460, 1_152_500),
            _ligne("Wylerholz", "Quartier", 2_538_210, 1_152_500),
            _ligne("Lausanne", "Ort", 2_538_060, 1_152_500),  # localité : seulement en repli
        ],
    )
    places = swissnames3d.load(shared, (6.5, 46.4, 6.8, 46.6))
    lon, lat = lv95_to_wgs84(2_538_060, 1_152_500)
    node = Node(id="osm/a", layer=Layer.ENERGIE, kind="substation", lon=lon, lat=lat)
    (out,) = name_by_quarter([node], tmp_path, places)
    assert out.attrs["nom"] == "Poste — Wylerholz"
