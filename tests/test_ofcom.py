"""Source OFCOM (stations de téléphonie mobile), testée hors ligne.

Le fichier de test reprend la forme du fichier national de l'OFCOM : GeoJSON en MN95
(EPSG:2056), sans identifiant, champs `station`, `typ_fr`, `power_fr`, `techno_fr`.
"""

import json
from pathlib import Path

import pytest

from cascadelab.core.geo import Zone, lv95_to_wgs84
from cascadelab.core.model import Layer
from cascadelab.pipeline.sources import REGISTRY, SourceRequest
from cascadelab.pipeline.sources.ofcom import OfcomSource

E0, N0 = 2_538_900, 1_152_800  # près du CHUV, en MN95
LON0, LAT0 = lv95_to_wgs84(E0, N0)
ZONE = Zone(name="test", lat=LAT0, lon=LON0, radius_m=1500)


def _station(station: str, e: int, n: int, typ: str = "Outdoor > 6 Werp") -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [e, n]},
        "properties": {
            "station": station,
            "typ_fr": typ,
            "power_fr": "Classe de puissance : moyenne (jusqu'à 5'000 W)",
            "techno_fr": "Technologie 4G,5G",
            "koord": f"{e},{n}",
        },
    }


def write_file(path: Path, crs: str = "EPSG:2056") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": crs}},
        "features": [
            _station("Swisscom LSRS", E0, N0, "Indoor ≤ 6 Werp"),  # dans la zone
            _station("Salt VD_0001A", E0 + 2_500, N0),  # 2,5 km : dans la marge
            _station("Sunrise ZH001-1", 2_683_000, 1_248_000),  # Zurich
        ],
    }
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _req(tmp_path: Path, buffer_m: float = 0.0) -> SourceRequest:
    return SourceRequest(
        city={"name": "test"},
        zone=ZONE,
        layers=(Layer.TELECOMS,),
        raw_dir=tmp_path / "raw",
        shared_dir=tmp_path / "commun",
        buffers={Layer.TELECOMS: buffer_m},
    )


def test_registered():
    assert REGISTRY["ofcom"] is OfcomSource


def test_parse_clips_to_zone_and_margin(tmp_path):
    req = _req(tmp_path, buffer_m=3_000)
    write_file(OfcomSource().path(req))
    nodes = {n.name: n for n in OfcomSource().parse(req)}
    assert set(nodes) == {"Swisscom LSRS", "Salt VD_0001A"}

    inside = nodes["Swisscom LSRS"]
    assert inside.layer is Layer.TELECOMS and inside.kind == "antenna"
    assert inside.id == f"ofcom/Swisscom LSRS/{E0},{N0}"
    assert inside.attrs == {
        "operateur": "Swisscom",
        "type_station": "Indoor ≤ 6 Werp",
        "puissance": "moyenne (jusqu'à 5'000 W)",
        "technologies": "4G,5G",
        "origine": "donnee",
    }
    assert nodes["Salt VD_0001A"].attrs["hors_zone"] is True


def test_parse_without_margin(tmp_path):
    req = _req(tmp_path)
    write_file(OfcomSource().path(req))
    assert [n.name for n in OfcomSource().parse(req)] == ["Swisscom LSRS"]


def test_layer_not_requested(tmp_path):
    req = _req(tmp_path)
    write_file(OfcomSource().path(req))
    req = SourceRequest(req.city, req.zone, (Layer.ENERGIE,), req.raw_dir, req.shared_dir)
    assert list(OfcomSource().parse(req)) == []


def test_missing_file(tmp_path):
    assert list(OfcomSource().parse(_req(tmp_path))) == []


def test_wrong_crs(tmp_path):
    req = _req(tmp_path)
    write_file(OfcomSource().path(req), crs="EPSG:4326")
    with pytest.raises(ValueError, match="2056"):
        list(OfcomSource().parse(req))
