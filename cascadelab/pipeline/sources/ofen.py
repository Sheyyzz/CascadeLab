"""Source OFEN : installations électriques d'une tension nominale supérieure à 36 kV.

Jeu de géodonnées officiel de l'Office fédéral de l'énergie (OFEN) et des
exploitants, publié sur geodienste.ch. Utilisation libre, citation de la source
obligatoire. Fiche : https://opendata.swiss/fr/dataset/elektrische-anlagen-mit-einer-nennspannung-von-uber-36-kv

On en lit les postes (table `station_point`) : ce sont des sites **observés**
(origine « donnée »), contrairement aux liens poste → site, qui restent estimés.
Le contour du poste (table `station_surface`), quand il existe, sert à reconnaître
le même poste dans OSM (voir `cascadelab/pipeline/clean/conflate.py`).

Les lignes (table `ligne_electrique`) ne deviennent pas des sites : seules leurs
extrémités sont lues, avec leur tension. Un poste OSM dont le contour contient
l'extrémité d'une ligne > 36 kV est raccordé à cette ligne (`conflate.py`).

Le jeu couvre toute la Suisse : il est téléchargé une fois dans le dossier commun
(`data/raw/_commun/ofen/`) puis découpé autour de la zone de chaque ville, comme
la source OSM. Limite connue : le jeu est incomplet, certains exploitants n'ont
pas encore livré leurs données (voir docs/sources.md).
"""

from __future__ import annotations

import io
import logging
import re
import shutil
import sqlite3
import urllib.request
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from cascadelab.core.geo import lv95_to_wgs84
from cascadelab.core.gpkg import Polygon, iter_features, srs_id
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.sources.base import SourceRequest, register

# Extrémité d'une ligne OFEN : nœud interne, consommé puis retiré par `conflate.py`
LINE_END_KIND = "_extremite_ligne_ofen"

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "url": "https://geodienste.ch/downloads/elektrische_anlagen_ueber_36kv?data_format=gpkg",
    "file": "elektrische_anlagen_ueber_36kv.gpkg",
    "user_agent": "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)",
    "timeout_s": 300,
    "refresh": False,  # True : retélécharger même si le fichier est déjà là (MAJ mensuelle)
    "points_table": "station_point",
    "surfaces_table": "station_surface",
    "lines_table": "ligne_electrique",
    "line_voltage_field": "tension",
    # type_de_station (modèle de l'OFEN) -> type de site du modèle commun.
    # Valeurs du jeu (déc. 2026) : sousStation (606), stationTransformatrice (273),
    # stationAeroSouterraine (7, passage ligne aérienne -> câble), centraleElectrique (5),
    # stationDeCouplage (2). On garde les postes qui transforment la tension vers le
    # réseau aval ; les autres types sont ignorés et signalés dans le journal.
    "station_kinds": {"sousStation": "substation", "stationTransformatrice": "substation"},
    # Propriétaires dont les postes alimentent le chemin de fer (16,7 Hz), réseau
    # séparé du réseau public 50 Hz : ils n'alimentent ni quartier ni hôpital. Ils
    # restent dans le graphe, marqués `reseau: traction`, exclus des règles des sites
    # civils (gardés pour de futurs liens avec les gares). Le GeoPackage n'a pas de
    # champ « réseau » pour les postes ; la même couche sur geo.admin
    # (ch.bfe.elektrische-anlagen_ueber_36, déc. 2026) en a un, stromnetztyp :
    # ses 111 postes « Bahnstrom » sont tous à « SBB », et aucun poste « SBB » n'est
    # en « Allgemeinstrom ». Voir docs/sources.md.
    "proprietaires_traction": ["SBB"],
}

SQLITE_MAGIC = b"SQLite format 3\x00"


def _to_wgs84(srs: int, x: float, y: float) -> tuple[float, float]:
    if srs == 2056:
        return lv95_to_wgs84(x, y)
    if srs == 4326:
        return x, y
    raise ValueError(
        f"Système de coordonnées non pris en charge : EPSG:{srs} (attendu 2056 ou 4326)"
    )


def _polygon_wgs84(srs: int, geom: tuple[str, Any] | None) -> list[Polygon]:
    if geom is None:
        return []
    kind, coords = geom
    polys = [coords] if kind == "Polygon" else coords if kind == "MultiPolygon" else []
    return [[[_to_wgs84(srs, x, y) for x, y in ring] for ring in poly] for poly in polys]


def _point(geom: tuple[str, Any] | None) -> tuple[float, float] | None:
    if geom is None:
        return None
    kind, coords = geom
    if kind == "Point":
        return coords
    if kind == "MultiPoint" and coords:
        return coords[0]
    return None


def _ends(geom: tuple[str, Any] | None) -> list[tuple[float, float]]:
    """Extrémités de chaque morceau d'une ligne (LineString ou MultiLineString)."""
    if geom is None:
        return []
    kind, coords = geom
    parts = [coords] if kind == "LineString" else coords if kind == "MultiLineString" else []
    return [p for part in parts if part for p in (part[0], part[-1])]


def _volts(value: object) -> str | None:
    """Tension d'une ligne en volts (« 110000 »), lue dans « S110kV », « 110 kV » ou « 110000 ».

    La forme exacte de la valeur dans le GeoPackage n'a pas pu être vérifiée depuis le
    cloud (la couche geo.admin écrit « S110kV ») : on lit le nombre suivi de « kV »,
    sinon un nombre seul en volts. Valeur illisible : None (la ligne reste > 36 kV).
    """
    text = str(value or "")
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*kV", text, re.IGNORECASE)
    if m:
        return str(round(float(m.group(1).replace(",", ".")) * 1000))
    m = re.fullmatch(r"\s*(\d+)\s*", text)
    return m.group(1) if m and int(m.group(1)) > 36_000 else None


def _save_download(data: bytes, dest: Path, name: str) -> None:
    """Enregistre le GeoPackage, qu'il arrive seul ou dans une archive zip."""
    if data[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            members = [m for m in z.namelist() if m.lower().endswith(".gpkg")]
            if not members:
                raise ValueError("Archive OFEN sans fichier .gpkg")
            with z.open(members[0]) as src, dest.open("wb") as out:
                shutil.copyfileobj(src, out)
    elif data[:16] == SQLITE_MAGIC:
        dest.write_bytes(data)
    else:
        raise ValueError(f"Réponse inattendue pour {name} (ni GeoPackage ni zip)")


@register("ofen")
class OfenSource:
    name = "ofen"
    national = True  # couvre tout le pays : découpé autour de la zone par le pipeline

    def __init__(self, settings: dict[str, Any] | None = None):
        self.settings = {**DEFAULTS, **(settings or {})}

    def path(self, req: SourceRequest) -> Path:
        base = req.shared_dir if req.shared_dir is not None else req.raw_dir
        return base / self.name / self.settings["file"]

    def fetch(self, req: SourceRequest) -> None:
        dest = self.path(req)
        if dest.exists() and not self.settings["refresh"]:
            log.info("OFEN : fichier déjà présent (%s), pas de téléchargement", dest)
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        log.info("OFEN : téléchargement du jeu national > 36 kV…")
        request = urllib.request.Request(
            self.settings["url"], headers={"User-Agent": self.settings["user_agent"]}
        )
        with urllib.request.urlopen(request, timeout=self.settings["timeout_s"]) as resp:
            data = resp.read()
        _save_download(data, dest, self.settings["file"])

    def parse(self, req: SourceRequest) -> Iterator[Node]:
        if Layer.ENERGIE not in req.layers:
            return
        path = self.path(req)
        if not path.exists():
            log.warning(
                "OFEN : %s absent. Lancer `cascadelab fetch` en ligne, ou le télécharger depuis %s",
                path,
                self.settings["url"],
            )
            return
        s = self.settings
        kinds: dict[str, str] = s["station_kinds"]
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            srs_points = srs_id(con, s["points_table"])
            srs_surfaces = srs_id(con, s["surfaces_table"])
        finally:
            con.close()

        surfaces = {
            rec["id"]: _polygon_wgs84(srs_surfaces, geom)
            for rec, geom in iter_features(path, s["surfaces_table"])
        }
        search = req.zone_for(Layer.ENERGIE)
        ignored: dict[str, int] = {}
        for rec, geom in iter_features(path, s["points_table"]):
            xy = _point(geom)
            if xy is None:
                continue
            lon, lat = _to_wgs84(srs_points, *xy)
            if not search.contains(lon, lat):
                continue
            kind = kinds.get(str(rec.get("type_de_station")))
            if kind is None:
                t = str(rec.get("type_de_station"))
                ignored[t] = ignored.get(t, 0) + 1
                continue
            attrs: dict[str, object] = {
                "operator": rec.get("proprietaire"),
                "type_de_station": rec.get("type_de_station"),
                "tension": "> 36 kV",  # périmètre du jeu de données
                "precision_position": rec.get("determination_planimetrique"),
                "origine": "donnee",
            }
            if rec.get("proprietaire") in s["proprietaires_traction"]:
                attrs["reseau"] = "traction"  # 16,7 Hz, exclu des règles des sites civils
            if surfaces.get(rec["id"]):
                attrs["_surface"] = surfaces[rec["id"]]  # retiré après rapprochement avec OSM
            if not req.zone.contains(lon, lat):
                attrs["hors_zone"] = True
            yield Node(
                id=f"ofen/{rec['id']}",
                layer=Layer.ENERGIE,
                kind=kind,
                lon=lon,
                lat=lat,
                name=rec.get("designation"),
                source=self.name,
                attrs={k: v for k, v in attrs.items() if v is not None},
            )
        for t, n in ignored.items():
            log.info("OFEN : %d poste(s) de type %r ignoré(s) (absent de station_kinds)", n, t)
        yield from self._line_ends(path, search)

    def _line_ends(self, path: Path, search: Any) -> Iterator[Node]:
        """Extrémités des lignes > 36 kV dans la zone, avec leur tension (nœuds internes)."""
        s = self.settings
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            srs = srs_id(con, s["lines_table"])
        except ValueError:
            log.info("OFEN : table %r absente, extrémités de lignes non lues", s["lines_table"])
            return
        finally:
            con.close()
        for i, (rec, geom) in enumerate(iter_features(path, s["lines_table"])):
            if str(rec.get("proprietaire")) in s["proprietaires_traction"]:
                continue  # ligne de traction 16,7 Hz : ne dit rien du réseau public
            volts = _volts(rec.get(s["line_voltage_field"]))
            for j, xy in enumerate(_ends(geom)):
                lon, lat = _to_wgs84(srs, *xy)
                if not search.contains(lon, lat):
                    continue
                attrs: dict[str, object] = {"ligne": rec.get("id"), "voltage": volts}
                yield Node(
                    id=f"ofen-ligne/{i}/{j}",
                    layer=Layer.ENERGIE,
                    kind=LINE_END_KIND,
                    lon=lon,
                    lat=lat,
                    name=None,
                    source=self.name,
                    attrs={k: v for k, v in attrs.items() if v is not None},
                )
