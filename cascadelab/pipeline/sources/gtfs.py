"""Source GTFS : arrêts de métro, de tram et de bus, d'après l'horaire officiel suisse.

Jeu « Timetable <année> (GTFS2020) » d'opentransportdata.swiss, tout le pays dans un
fichier zip (≈ 290 Mo). Utilisation libre, citation de la source obligatoire.
Fiche : https://opendata.swiss/fr/dataset/fahrplan-2026-gtfs2020

Le fichier est téléchargé une fois dans le dossier commun (`data/raw/_commun/gtfs/`)
puis découpé autour de la zone de chaque ville, comme la source OFEN. Rien n'est
propre à Lausanne : un arrêt est gardé s'il est dans la zone et desservi par une
ligne de métro, de tram ou de bus, quel que soit l'exploitant.

Lecture (référence GTFS : https://gtfs.org/documentation/schedule/reference/) :

1. `stops.txt`   arrêts de la zone ; les quais d'une même gare sont regroupés sous
                 leur `parent_station` (un nœud par gare ou arrêt) ;
2. `stop_times.txt` courses (`trip_id`) qui passent par ces arrêts ;
3. `trips.txt`   ligne (`route_id`) de chaque course ;
4. `routes.txt`  type de transport (`route_type`) et nom de la ligne.
"""

from __future__ import annotations

import csv
import io
import logging
import shutil
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.sources.base import SourceRequest, register

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    # Un jeu par année d'horaire ; le plus récent publié est pris (année suivante,
    # sinon année en cours). Lien permanent vers le dernier fichier du jeu.
    "url": "https://data.opentransportdata.swiss/dataset/timetable-{year}-gtfs2020/permalink",
    "file": "gtfs.zip",
    "user_agent": "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)",
    "timeout_s": 600,
    "refresh": False,  # True : retélécharger même si le fichier est déjà là
    # route_type -> type de site. Valeurs GTFS de base (0 tram, 1 métro, 3 bus) et
    # types étendus utilisés par le jeu suisse (« Extended GTFS Route Types » de
    # Google : 400-404 métro, 700-716 bus, 900-906 tram). Un arrêt desservi par
    # plusieurs types prend le premier de cette liste. Train, bateau, funiculaire :
    # pas retenus (étape 2 du plan : « métro m1/m2, bus », plus le tram).
    "kinds": {
        "metro_station": [1, 400, 401, 402, 403, 404],
        "tram_stop": [0, *range(900, 907)],
        "bus_stop": [3, *range(700, 717)],
    },
}


def _rows(z: zipfile.ZipFile, name: str) -> Iterator[dict[str, str]]:
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))


def read_stops(
    path: Path, kinds: dict[str, list[int]], inside: Any
) -> list[tuple[str, str, float, float, str | None, list[str]]]:
    """Gares et arrêts de la zone desservis par les types de `kinds`.

    `inside(lon, lat)` dit si un point est dans la zone. Renvoie, par gare :
    (id, type de site, lon, lat, nom, lignes).
    """
    kind_of = {t: k for k, types in kinds.items() for t in types}
    with zipfile.ZipFile(path) as z:
        # 1. arrêts de la zone, regroupés par gare
        station: dict[str, str] = {}  # stop_id -> id de la gare
        place: dict[str, tuple[float, float, str]] = {}  # gare -> lon, lat, nom
        for r in _rows(z, "stops.txt"):
            lon, lat = float(r["stop_lon"]), float(r["stop_lat"])
            sid = r["stop_id"]
            if r.get("location_type") == "1":
                place[sid] = (lon, lat, r["stop_name"])  # la gare elle-même fait foi
            elif inside(lon, lat):
                parent = r.get("parent_station") or sid
                station[sid] = parent
                place.setdefault(parent, (lon, lat, r["stop_name"]))
        # 2. courses qui passent par ces arrêts
        trips: dict[str, set[str]] = {}  # trip_id -> gares
        for r in _rows(z, "stop_times.txt"):
            st = station.get(r["stop_id"])
            if st is not None:
                trips.setdefault(r["trip_id"], set()).add(st)
        # 3 et 4. lignes de ces courses
        routes = {r["route_id"]: r for r in _rows(z, "routes.txt")}
        served: dict[str, dict[str, str]] = {}  # gare -> {route_id: type de site}
        names: dict[str, set[str]] = {}
        for r in _rows(z, "trips.txt"):
            stations = trips.get(r["trip_id"])
            route = routes.get(r["route_id"])
            if not stations or route is None:
                continue
            kind = kind_of.get(int(route["route_type"]))
            if kind is None:
                continue
            for st in stations:
                served.setdefault(st, {})[r["route_id"]] = kind
                names.setdefault(st, set()).add(route["route_short_name"])

    out = []
    for st, by_route in served.items():
        found = set(by_route.values())
        kind = next(k for k in kinds if k in found)  # ordre de `kinds` : métro d'abord
        lon, lat, name = place[st]
        out.append((st, kind, lon, lat, name or None, sorted(names[st])))
    return sorted(out)


@register("gtfs")
class GtfsSource:
    name = "gtfs"

    def __init__(self, settings: dict[str, Any] | None = None):
        self.settings = {**DEFAULTS, **(settings or {})}

    def path(self, req: SourceRequest) -> Path:
        base = req.shared_dir if req.shared_dir is not None else req.raw_dir
        return base / self.name / self.settings["file"]

    def fetch(self, req: SourceRequest) -> None:
        dest = self.path(req)
        if dest.exists() and not self.settings["refresh"]:
            log.info("GTFS : fichier déjà présent (%s), pas de téléchargement", dest)
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        year = date.today().year
        for y in (year + 1, year):
            url = self.settings["url"].format(year=y)
            request = urllib.request.Request(
                url, headers={"User-Agent": self.settings["user_agent"]}
            )
            try:
                log.info("GTFS : téléchargement de l'horaire %d (≈ 300 Mo)…", y)
                with urllib.request.urlopen(request, timeout=self.settings["timeout_s"]) as resp:
                    with dest.with_suffix(".part").open("wb") as out:
                        shutil.copyfileobj(resp, out)
                break
            except urllib.error.HTTPError as e:
                if e.code != 404 or y == year:
                    raise
                log.info("GTFS : horaire %d pas encore publié", y)
        dest.with_suffix(".part").replace(dest)

    def parse(self, req: SourceRequest) -> Iterator[Node]:
        if Layer.TRANSPORTS not in req.layers:
            return
        path = self.path(req)
        if not path.exists():
            log.warning("GTFS : %s absent. Lancer `cascadelab fetch` en ligne.", path)
            return
        log.info("GTFS : lecture des arrêts de la zone (≈ 1 min)…")
        for sid, kind, lon, lat, name, lines in read_stops(
            path, self.settings["kinds"], req.zone.contains
        ):
            yield Node(
                id=f"gtfs/{sid}",
                layer=Layer.TRANSPORTS,
                kind=kind,
                lon=lon,
                lat=lat,
                name=name,
                source=self.name,
                attrs={"lignes": ", ".join(lines), "origine": "donnee"},
            )
