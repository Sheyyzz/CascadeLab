"""Source OFCOM : stations de téléphonie mobile.

Jeu officiel de l'Office fédéral de la communication (OFCOM), publié sur geo.admin.ch
(couche `ch.bakom.standorte-mobilfunkanlagen`). Fiche :
https://opendata.swiss/fr/dataset/mobilfunkanlagen ; explication des champs :
https://www.bakom.admin.ch/fr/explications-concernant-la-carte-synoptique

Les stations sont des sites **observés** (origine « donnée »). Le fichier couvre toute
la Suisse (GeoJSON, MN95) : il est téléchargé une fois dans le dossier commun
(`data/raw/_commun/ofcom/`) puis découpé autour de la zone de chaque ville, comme la
source OFEN. La documentation de geo.admin demande de passer par ce fichier (service
STAC) plutôt que d'interroger l'API morceau par morceau pour récupérer une couche entière.
"""

from __future__ import annotations

import json
import logging
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from cascadelab.core.geo import lv95_to_wgs84
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.sources.base import SourceRequest, register

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "url": "https://data.geo.admin.ch/ch.bakom.standorte-mobilfunkanlagen/"
    "standorte-mobilfunkanlagen/standorte-mobilfunkanlagen_2056.json",
    "file": "standorte-mobilfunkanlagen_2056.json",
    "user_agent": "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)",
    "timeout_s": 300,
    "refresh": False,  # True : retélécharger même si le fichier est déjà là
}

PREFIXES = ("Classe de puissance : ", "Technologie ")


def _clean(value: Any) -> str | None:
    """Retire le libellé répété dans chaque valeur (« Technologie 4G,5G » → « 4G,5G »)."""
    if not value:
        return None
    text = str(value)
    for p in PREFIXES:
        text = text.removeprefix(p)
    return text


@register("ofcom")
class OfcomSource:
    name = "ofcom"

    def __init__(self, settings: dict[str, Any] | None = None):
        self.settings = {**DEFAULTS, **(settings or {})}

    def path(self, req: SourceRequest) -> Path:
        base = req.shared_dir if req.shared_dir is not None else req.raw_dir
        return base / self.name / self.settings["file"]

    def fetch(self, req: SourceRequest) -> None:
        dest = self.path(req)
        if dest.exists() and not self.settings["refresh"]:
            log.info("OFCOM : fichier déjà présent (%s), pas de téléchargement", dest)
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        log.info("OFCOM : téléchargement des stations de téléphonie mobile…")
        request = urllib.request.Request(
            self.settings["url"], headers={"User-Agent": self.settings["user_agent"]}
        )
        with urllib.request.urlopen(request, timeout=self.settings["timeout_s"]) as resp:
            data = resp.read()
        json.loads(data)  # refuse une réponse qui n'est pas du JSON
        dest.write_bytes(data)

    def parse(self, req: SourceRequest) -> Iterator[Node]:
        if Layer.TELECOMS not in req.layers:
            return
        path = self.path(req)
        if not path.exists():
            log.warning(
                "OFCOM : %s absent. Lancer `cascadelab fetch` en ligne, ou le télécharger : %s",
                path,
                self.settings["url"],
            )
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        crs = str(data.get("crs", {}).get("properties", {}).get("name", ""))
        if not crs.endswith("2056"):
            raise ValueError(f"OFCOM : coordonnées en {crs!r}, attendu EPSG:2056")
        search = req.zone_for(Layer.TELECOMS)
        bbox = search.bbox()
        for feat in data["features"]:
            geom = feat.get("geometry") or {}
            if geom.get("type") != "Point":
                continue
            e, n = geom["coordinates"][:2]
            lon, lat = lv95_to_wgs84(e, n)
            if bbox and not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
                continue
            if not search.contains(lon, lat):
                continue
            p = feat.get("properties", {})
            station = p.get("station") or None
            attrs: dict[str, object] = {
                # « Station : indication de l'opérateur et du nom de la station » (OFCOM)
                "operateur": station.split()[0] if station else None,
                "type_station": p.get("typ_fr") or None,
                "puissance": _clean(p.get("power_fr")),
                "technologies": _clean(p.get("techno_fr")),
                "origine": "donnee",
            }
            if not req.zone.contains(lon, lat):
                attrs["hors_zone"] = True
            yield Node(
                # Le fichier n'a pas d'identifiant : nom + position MN95 (uniques ensemble)
                id=f"ofcom/{station}/{int(e)},{int(n)}",
                layer=Layer.TELECOMS,
                kind="antenna",
                lon=lon,
                lat=lat,
                name=station,
                source=self.name,
                attrs={k: v for k, v in attrs.items() if v is not None},
            )
