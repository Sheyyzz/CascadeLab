"""Source OFEN (postes > 36 kV) et rapprochement avec OSM, testés hors ligne.

Le GeoPackage de test est construit à la volée : mêmes tables et colonnes que le
jeu de l'OFEN (station_point, station_surface, ligne_electrique), coordonnées en MN95
(EPSG:2056).
"""

import io
import sqlite3
import struct
import zipfile
from pathlib import Path

import pytest

from cascadelab.core.geo import Zone, distance_m, lv95_to_wgs84
from cascadelab.core.gpkg import point_in_polygon, read_geometry
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.clean import ConflateReport, conflate
from cascadelab.pipeline.sources import REGISTRY, SourceRequest
from cascadelab.pipeline.sources.ofen import LINE_END_KIND, OfenSource, _save_download, _volts
from cascadelab.pipeline.sources.osm import OUTLINE_KEY

# Poste fictif près du CHUV, en MN95
E0, N0 = 2_538_900.0, 1_152_800.0
LON0, LAT0 = lv95_to_wgs84(E0, N0)
ZONE = Zone(name="test", lat=LAT0, lon=LON0, radius_m=1500)


def _gp(wkb: bytes, srs: int = 2056) -> bytes:
    """En-tête GeoPackage sans enveloppe (drapeaux : petit-boutiste) + WKB."""
    return b"GP" + bytes([0, 0b1]) + struct.pack("<i", srs) + wkb


def _wkb_point(x: float, y: float) -> bytes:
    return struct.pack("<BIdd", 1, 1, x, y)


def _wkb_square(x: float, y: float, half: float) -> bytes:
    ring = [(x - half, y - half), (x + half, y - half), (x + half, y + half), (x - half, y + half)]
    ring.append(ring[0])
    return (
        struct.pack("<BII", 1, 3, 1)
        + struct.pack("<I", len(ring))
        + b"".join(struct.pack("<dd", *p) for p in ring)
    )


COLS = (
    "fid INTEGER PRIMARY KEY, wkb_geometry BLOB, t_id INTEGER, id TEXT, designation TEXT, "
    "proprietaire TEXT, determination_planimetrique TEXT, type_de_station TEXT"
)


def _wkb_line(points: list[tuple[float, float]]) -> bytes:
    return struct.pack("<BII", 1, 2, len(points)) + b"".join(struct.pack("<dd", *p) for p in points)


# Poste fictif absent du jeu OFEN, au bout d'une ligne 110 kV (cas de l'UW Herti, Zoug)
E_HERTI, N_HERTI = E0 + 1200, N0 - 600


def make_gpkg(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute(
        "create table gpkg_geometry_columns (table_name TEXT, column_name TEXT, "
        "geometry_type_name TEXT, srs_id INTEGER, z INTEGER, m INTEGER)"
    )
    rows = [
        # id, nom, x, y, type, contour ?
        ("A", "UW Bugnon", E0, N0, "sousStation", True),
        ("B", "UW Sans contour", E0 + 800, N0, "sousStation", False),
        ("C", "Autre type", E0 - 500, N0, "autreType", True),
        ("D", "UW Zurich", 2_683_000.0, 1_248_000.0, "sousStation", True),
    ]
    for table, geom in (("station_point", "POINT"), ("station_surface", "POLYGON")):
        con.execute(f"create table {table} ({COLS})")
        con.execute(
            "insert into gpkg_geometry_columns values (?, 'wkb_geometry', ?, 2056, 0, 0)",
            (table, geom),
        )
        for i, (sid, name, x, y, kind, has_surface) in enumerate(rows):
            if table == "station_point":
                blob = _gp(_wkb_point(x, y))
            else:
                blob = _gp(_wkb_square(x, y, 40)) if has_surface else None
            owner = "SBB" if sid == "B" else "SI test"
            con.execute(
                f"insert into {table} values (?, ?, ?, ?, ?, ?, 'precise', ?)",
                (i, blob, i, sid, name, owner, kind),
            )
    con.execute(
        "create table ligne_electrique (fid INTEGER PRIMARY KEY, wkb_geometry BLOB, "
        "id TEXT, designation TEXT, proprietaire TEXT, tension TEXT)"
    )
    con.execute(
        "insert into gpkg_geometry_columns values "
        "('ligne_electrique', 'wkb_geometry', 'LINESTRING', 2056, 0, 0)"
    )
    lines = [
        ("L1", "UW Bugnon - Herti", "Axpo", "S110kV", [(E0, N0), (E_HERTI, N_HERTI)]),
        ("L2", "Ligne CFF", "SBB", "S132kV", [(E0, N0 + 500), (E_HERTI, N_HERTI)]),
    ]
    for i, (lid, name, owner, tension, pts) in enumerate(lines):
        con.execute(
            "insert into ligne_electrique values (?, ?, ?, ?, ?, ?)",
            (i, _gp(_wkb_line(pts)), lid, name, owner, tension),
        )
    con.commit()
    con.close()
    return path


@pytest.fixture
def req(tmp_path):
    shared = tmp_path / "_commun"
    make_gpkg(shared / "ofen" / "elektrische_anlagen_ueber_36kv.gpkg")
    return SourceRequest(
        city={"name": "Test"},
        zone=ZONE,
        layers=(Layer.ENERGIE,),
        raw_dir=tmp_path / "raw",
        buffers={Layer.ENERGIE: 3000},
        shared_dir=shared,
    )


def test_formules_swisstopo_exemple_officiel():
    # Exemple de contrôle du document swisstopo : E 2 700 000, N 1 100 000
    # -> λ = 8° 43' 49.79", φ = 46° 02' 38.87" (à 0,1" près)
    lon, lat = lv95_to_wgs84(2_700_000, 1_100_000)
    assert abs(lon - (8 + 43 / 60 + 49.79 / 3600)) < 0.1 / 3600
    assert abs(lat - (46 + 2 / 60 + 38.87 / 3600)) < 0.1 / 3600


def test_lecture_geometrie_geopackage():
    assert read_geometry(_gp(_wkb_point(1.0, 2.0))) == ("Point", (1.0, 2.0))
    kind, poly = read_geometry(_gp(_wkb_square(0, 0, 1)))
    assert kind == "Polygon" and len(poly[0]) == 5
    assert read_geometry(None) is None


def test_point_dans_polygone():
    _, poly = read_geometry(_gp(_wkb_square(0, 0, 1)))
    assert point_in_polygon(0.5, 0.5, poly)
    assert not point_in_polygon(2, 0, poly)


def test_source_enregistree():
    assert REGISTRY["ofen"] is OfenSource


def test_parse_postes_de_la_zone(req):
    nodes = {n.name: n for n in OfenSource().parse(req) if n.kind != LINE_END_KIND}
    # A dans la zone, B à 800 m ; C ignoré (type non listé) ; D à Zurich, hors marge
    assert set(nodes) == {"UW Bugnon", "UW Sans contour"}
    a = nodes["UW Bugnon"]
    assert a.source == "ofen" and a.kind == "substation" and a.layer is Layer.ENERGIE
    assert a.attrs["origine"] == "donnee" and a.attrs["tension"] == "> 36 kV"
    assert a.attrs["operator"] == "SI test" and "_surface" in a.attrs
    assert "_surface" not in nodes["UW Sans contour"].attrs
    assert distance_m(a.lon, a.lat, LON0, LAT0) < 1


def test_fichier_absent_ne_bloque_pas(tmp_path):
    r = SourceRequest({"name": "T"}, ZONE, (Layer.ENERGIE,), tmp_path, shared_dir=tmp_path)
    assert list(OfenSource().parse(r)) == []


def test_telechargement_zip_ou_gpkg(tmp_path):
    gpkg = make_gpkg(tmp_path / "src.gpkg").read_bytes()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("dossier/elektrische_anlagen_ueber_36kv.gpkg", gpkg)
    for i, data in enumerate((gpkg, buf.getvalue())):
        dest = tmp_path / f"out{i}.gpkg"
        _save_download(data, dest, "test")
        assert dest.read_bytes() == gpkg
    with pytest.raises(ValueError):
        _save_download(b"<html>erreur</html>", tmp_path / "x.gpkg", "test")


def test_rapprochement_osm_dans_le_contour(req):
    ofen = list(OfenSource().parse(req))
    osm_inside = Node(
        "osm/node/1",
        Layer.ENERGIE,
        "substation",
        LON0 + 0.0001,
        LAT0,
        "Poste du Bugnon",
        "osm",
        attrs={"voltage": "125000;11000"},
    )
    osm_outside = Node(
        "osm/node/2", Layer.ENERGIE, "substation", LON0 + 0.004, LAT0, "Poste de quartier", "osm"
    )
    report = ConflateReport()
    out = {n.id: n for n in conflate([*ofen, osm_inside, osm_outside], report)}
    assert "osm/node/1" not in out and "osm/node/2" in out
    a = next(n for n in out.values() if n.name == "UW Bugnon")
    assert a.attrs["merged_ids"] == ["osm/node/1"] and a.attrs["osm_name"] == "Poste du Bugnon"
    assert a.attrs["voltage"] == "125000;11000" and a.attrs["tension"] == "> 36 kV"
    assert all("_surface" not in n.attrs for n in out.values())
    assert report.merged == 1 and report.without_surface == 1


def test_dedoublonnage_ne_melange_pas_les_sources():
    from cascadelab.pipeline.clean import deduplicate

    ofen = Node("ofen/X", Layer.ENERGIE, "substation", LON0, LAT0, None, "ofen")
    osm = Node("osm/node/9", Layer.ENERGIE, "substation", LON0, LAT0 + 0.0003, "Poste", "osm")
    assert len(deduplicate([ofen, osm])) == 2


def test_postes_cff_marques_traction(req):
    """Postes « SBB » de l'OFEN : courant de traction 16,7 Hz, gardés mais marqués."""
    nodes = {n.name: n for n in OfenSource().parse(req) if n.name}
    assert nodes["UW Sans contour"].attrs["reseau"] == "traction"
    assert "reseau" not in nodes["UW Bugnon"].attrs


def _carre_wgs84(e: float, n: float, half: float) -> list:
    ring = [(e - half, n - half), (e + half, n - half), (e + half, n + half), (e - half, n + half)]
    return [[[lv95_to_wgs84(x, y) for x, y in [*ring, ring[0]]]]]


def test_tension_des_lignes():
    assert _volts("S110kV") == "110000" and _volts("220 kV") == "220000"
    assert _volts("132000") == "132000" and _volts("inconnue") is None


def test_extremites_des_lignes(req):
    ends = [n for n in OfenSource().parse(req) if n.kind == LINE_END_KIND]
    # ligne L1 seulement (L2 appartient aux CFF), ses deux extrémités dans la zone
    assert len(ends) == 2 and {e.attrs["voltage"] for e in ends} == {"110000"}


def test_rapprochement_point_ofen_dans_le_contour_osm(req):
    """Contour officiel absent (poste B) : le point OFEN dans le contour OSM suffit."""
    ofen = [n for n in OfenSource().parse(req) if n.name != "UW Bugnon"]
    lon, lat = lv95_to_wgs84(E0 + 830, N0 + 30)  # nœud OSM décalé de 40 m du point OFEN
    osm = Node(
        "osm/way/5",
        Layer.ENERGIE,
        "substation",
        lon,
        lat,
        "Poste",
        "osm",
        attrs={OUTLINE_KEY: _carre_wgs84(E0 + 800, N0, 60)},
    )
    report = ConflateReport()
    out = {n.id: n for n in conflate([*ofen, osm], report)}
    assert "osm/way/5" not in out
    b = next(n for n in out.values() if n.name == "UW Sans contour")
    assert b.attrs["merged_ids"] == ["osm/way/5"]
    assert report.merged == 1 and report.by_osm_outline == 1


def test_poste_osm_au_bout_d_une_ligne_ofen(req):
    """Poste absent du jeu OFEN mais au bout d'une ligne 110 kV : > 36 kV, 110 kV (OFEN)."""
    ofen = list(OfenSource().parse(req))
    lon, lat = lv95_to_wgs84(E_HERTI + 20, N_HERTI)
    herti = Node(
        "osm/way/7",
        Layer.ENERGIE,
        "substation",
        lon,
        lat,
        "Unterwerk Herti",
        "osm",
        attrs={OUTLINE_KEY: _carre_wgs84(E_HERTI, N_HERTI, 50)},
    )
    lon2, lat2 = lv95_to_wgs84(E_HERTI + 400, N_HERTI)
    loin = Node(
        "osm/way/8",
        Layer.ENERGIE,
        "substation",
        lon2,
        lat2,
        "Poste",
        "osm",
        attrs={OUTLINE_KEY: _carre_wgs84(E_HERTI + 400, N_HERTI, 50)},
    )
    report = ConflateReport()
    out = {n.id: n for n in conflate([*ofen, herti, loin], report)}
    h = out["osm/way/7"]
    assert h.attrs["tension"] == "> 36 kV" and h.attrs["tension_origine"] == "ligne_ofen"
    assert h.attrs["tension_ofen"] == "110000"
    assert "tension" not in out["osm/way/8"].attrs
    assert report.by_line_end == 1
    assert all(n.kind != LINE_END_KIND for n in out.values())
