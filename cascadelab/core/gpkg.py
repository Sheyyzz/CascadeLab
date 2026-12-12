"""Lecture minimale des GeoPackage (sans GDAL ni geopandas).

Un GeoPackage est une base SQLite (norme OGC 12-128r18). Chaque géométrie est
stockée en binaire : un en-tête GeoPackage suivi d'une géométrie WKB
(norme OGC 06-103r4, Simple Features). On lit ici les points, les lignes et les
polygones : postes électriques et lignes > 36 kV.

- OGC GeoPackage Encoding Standard 1.3, § 2.1.3 « Geometry encoding » :
  https://www.geopackage.org/spec131/#gpb_format
- OGC Simple Feature Access, Part 1, § 8.2 « Well-known Binary Representation » :
  https://www.ogc.org/standard/sfa/
"""

from __future__ import annotations

import sqlite3
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any

Ring = list[tuple[float, float]]
Polygon = list[Ring]  # anneau extérieur puis trous

# Taille de l'enveloppe selon le code des bits 1 à 3 de l'octet de drapeaux (GeoPackage § 2.1.3)
_ENVELOPE_BYTES = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


def _wkb_start(blob: bytes) -> int:
    """Position du WKB après l'en-tête GeoPackage ('GP', version, drapeaux, srs_id, enveloppe)."""
    if blob[:2] != b"GP":
        raise ValueError("Géométrie GeoPackage invalide (en-tête 'GP' absent)")
    flags = blob[3]
    envelope = (flags >> 1) & 0b111
    if envelope not in _ENVELOPE_BYTES:
        raise ValueError(f"Code d'enveloppe GeoPackage inconnu : {envelope}")
    return 8 + _ENVELOPE_BYTES[envelope]


def is_empty(blob: bytes) -> bool:
    """Bit 4 de l'octet de drapeaux : géométrie vide."""
    return bool(blob[3] & 0b10000)


class _Reader:
    def __init__(self, data: bytes, pos: int):
        self.data, self.pos = data, pos
        self.order = "<"

    def byte_order(self) -> None:
        self.order = "<" if self.data[self.pos] == 1 else ">"
        self.pos += 1

    def uint(self) -> int:
        (v,) = struct.unpack_from(self.order + "I", self.data, self.pos)
        self.pos += 4
        return int(v)

    def point(self, dims: int) -> tuple[float, float]:
        vals = struct.unpack_from(self.order + "d" * dims, self.data, self.pos)
        self.pos += 8 * dims
        return float(vals[0]), float(vals[1])


def _type_and_dims(code: int) -> tuple[int, int]:
    """Type de base et nombre de coordonnées, codes ISO (1001, 2001, 3001) et EWKB."""
    ewkb_z, ewkb_m = bool(code & 0x80000000), bool(code & 0x40000000)
    code &= 0x0FFFFFFF
    base, iso = code % 1000, code // 1000
    dims = 2 + (iso in (1, 2)) + (iso == 3) * 2 + ewkb_z + ewkb_m
    return base, dims


def _read(r: _Reader) -> tuple[str, Any]:
    r.byte_order()
    base, dims = _type_and_dims(r.uint())
    if base == 1:
        return "Point", r.point(dims)
    if base == 2:
        return "LineString", [r.point(dims) for _ in range(r.uint())]
    if base == 3:
        return "Polygon", [[r.point(dims) for _ in range(r.uint())] for _ in range(r.uint())]
    if base in (4, 5, 6):  # MultiPoint, MultiLineString, MultiPolygon
        parts = [_read(r)[1] for _ in range(r.uint())]
        return {4: "MultiPoint", 5: "MultiLineString", 6: "MultiPolygon"}[base], parts
    raise ValueError(f"Type de géométrie WKB non pris en charge : {base}")


def read_geometry(blob: bytes | None) -> tuple[str, Any] | None:
    """(type, coordonnées) d'une géométrie GeoPackage, ou None si elle est absente ou vide."""
    if not blob or is_empty(blob):
        return None
    return _read(_Reader(blob, _wkb_start(blob)))


def srs_id(con: sqlite3.Connection, table: str) -> int:
    row = con.execute(
        "select srs_id from gpkg_geometry_columns where table_name = ?", (table,)
    ).fetchone()
    if row is None:
        raise ValueError(f"Table {table!r} absente de gpkg_geometry_columns")
    return int(row[0])


def geometry_column(con: sqlite3.Connection, table: str) -> str:
    row = con.execute(
        "select column_name from gpkg_geometry_columns where table_name = ?", (table,)
    ).fetchone()
    if row is None:
        raise ValueError(f"Table {table!r} absente de gpkg_geometry_columns")
    return str(row[0])


def iter_features(path: Path, table: str) -> Iterator[tuple[dict[str, Any], Any]]:
    """(attributs, géométrie) de chaque ligne d'une table du GeoPackage."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        geom_col = geometry_column(con, table)
        cur = con.execute(f'select * from "{table}"')
        cols = [d[0] for d in cur.description]
        for row in cur:
            rec = dict(zip(cols, row, strict=True))
            yield rec, read_geometry(rec.pop(geom_col))
    finally:
        con.close()


def point_in_polygon(x: float, y: float, polygon: Polygon) -> bool:
    """Test du point dans un polygone par parité des croisements (ray casting).

    Shimrat (1962), « Algorithm 112: Position of point relative to polygon »,
    Communications of the ACM 5(8):434. https://doi.org/10.1145/368637.368653
    Un point dans un trou n'est pas dans le polygone.
    """
    inside = False
    for ring in polygon:
        n = len(ring)
        for i in range(n):
            x1, y1 = ring[i]
            x2, y2 = ring[(i + 1) % n]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside
