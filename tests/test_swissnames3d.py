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
    assert [(p["name"], p["rank"]) for p in places] == [("Béthusy", 4), ("Hôpitaux", 3)]
    assert swissnames3d.load(tmp_path / "vide", (6.5, 46.4, 6.8, 46.6)) is None


def test_sous_quartier_le_plus_proche_de_la_commune(tmp_path):
    (tmp_path / "quartiers.json").write_text(json.dumps(LIEUX), encoding="utf-8")
    shared = _archive(
        tmp_path / "commun",
        [
            _ligne("Béthusy", "Quartierteil", 2_538_000, 1_152_500),
            _ligne("Chailly", "Quartierteil", 2_540_000, 1_153_000),
            _ligne("Hôpitaux", "Quartier", 2_538_050, 1_152_500),  # plus proche, moins fin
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
    assert out["osm/a"]["nom"] == "Poste — Béthusy 1"  # deux postes : numérotés
    assert out["osm/a"]["code"] == "PST-BET-01"
    assert out["osm/b"]["nom"] == "Poste — Béthusy 2"  # jamais le nom d'une autre commune
