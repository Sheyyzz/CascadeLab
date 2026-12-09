"""Source OFS (population par hectare) et comptage des personnes touchées, hors ligne."""

import json

from cascadelab.core.geo import Zone, distance_m, lv95_to_wgs84
from cascadelab.core.model import Layer, Node
from cascadelab.engine.personnes import people_affected
from cascadelab.pipeline.sources import REGISTRY, SourceRequest
from cascadelab.pipeline.sources.ofs import OfsSource, reli_to_lv95

# Hectare du CHUV, coin sud-ouest en MN95 : 2 538 900 / 1 152 800
LON0, LAT0 = lv95_to_wgs84(2_538_950, 1_152_850)
ZONE = Zone(name="test", lat=LAT0, lon=LON0, radius_m=150)


def _req(tmp_path):
    return SourceRequest(city={}, zone=ZONE, layers=(Layer.POPULATION,), raw_dir=tmp_path)


def test_enregistree():
    assert REGISTRY["ofs"] is OfsSource


def test_reli_coin_sud_ouest():
    # 4 premiers chiffres = E (hm), 4 derniers = N (hm), en MN03 : + 2 000 000 / 1 000 000
    assert reli_to_lv95(53891528) == (2_538_900, 1_152_800)
    assert reli_to_lv95(5371234) == (2_053_700, 1_123_400)  # zéro de tête perdu


def test_fetch_pages_et_annee(tmp_path, monkeypatch):
    pages = [
        [(53891528, 120), (53891529, 3)],
        [(53891529, 3), (53901528, 40)],  # chevauchement d'un résultat entre pages
        [(53901528, 40)],
    ]
    calls = []

    def fake_get(self, url):
        calls.append(url)
        if "layersConfig" in url:
            return {self.settings["layer"]: {"timestamps": ["2024", "2025", "1990"]}}
        page = pages[min(len(calls) - 2, len(pages) - 1)]
        return {"results": [{"attributes": {"reli": r, "number": n}} for r, n in page]}

    monkeypatch.setattr(OfsSource, "_get", fake_get)
    OfsSource({"page": 2}).fetch(_req(tmp_path))
    data = json.loads((tmp_path / "hectares.json").read_text())
    assert data["year"] == "2025"
    assert "timeInstant=2025" in calls[1]
    assert data["cells"] == {"53891528": 120, "53891529": 3, "53901528": 40}


def test_parse_centre_masque_et_zone(tmp_path):
    cells = {"53891528": 120, "53891529": 3, "54501600": 50}  # le dernier est loin
    (tmp_path / "hectares.json").write_text(json.dumps({"year": "2025", "cells": cells}))
    nodes = {n.id: n for n in OfsSource().parse(_req(tmp_path))}
    assert set(nodes) == {"ofs/53891528", "ofs/53891529"}
    chuv = nodes["ofs/53891528"]
    assert chuv.layer is Layer.POPULATION and chuv.kind == "hectare"
    assert distance_m(chuv.lon, chuv.lat, LON0, LAT0) < 1  # centre de la case
    assert chuv.attrs["habitants"] == 120 and chuv.attrs["masque"] is False
    assert nodes["ofs/53891529"].attrs["masque"] is True
    assert chuv.name != nodes["ofs/53891529"].name  # pas fusionnés par le dédoublonnage


def _hectare(i, habitants, masque=False):
    return Node(
        f"ofs/{i}",
        Layer.POPULATION,
        "hectare",
        0,
        0,
        attrs={"habitants": habitants, "masque": masque},
    )


def test_personnes_touchees_fourchette():
    nodes = [
        _hectare(1, 100),
        _hectare(2, 3, masque=True),
        _hectare(3, 50),
        Node("poste", Layer.ENERGIE, "substation", 0, 0),
    ]
    p = {"ofs/1": 1.0, "ofs/2": 1.0, "ofs/3": 0.5, "poste": 1.0}
    # max = 100 + 3 + 0,5 × 50 ; min = 100 + 1 + 0,5 × 50
    assert people_affected(nodes, p) == {"min": 126.0, "max": 128.0}
    assert people_affected(nodes, {}) == {"min": 0.0, "max": 0.0}
