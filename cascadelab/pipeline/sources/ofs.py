"""Source OFS : population résidante permanente par hectare (STATPOP).

Statistique de la population et des ménages (STATPOP) de l'Office fédéral de la
statistique (OFS), publiée en grille de 100 m × 100 m. Couche
`ch.bfs.volkszaehlung-bevoelkerungsstatistik_einwohner` de geo.admin.ch, lue avec
le service `identify` de l'API (même hôte que le géocodage, voir adresses.py).
Fiche : https://opendata.swiss/fr/dataset/bevolkerungsstatistik-einwohner
(opendata.swiss : « usage libre » ; la métainformation de l'OFS dit OPEN-BY-ASK,
voir docs/sources.md). Source à citer : OFS.

Chaque hectare habité devient un nœud de la couche population (kind « hectare »),
placé au centre de la case. Ce sont les « people » de Mühlhofer et al. (2023) :
des usagers finaux, reliés aux services par les règles de dépendance.

Lecture de l'identifiant RELI : 8 chiffres, les 4 premiers = coordonnée E (MN03)
du coin sud-ouest en hectomètres, les 4 derniers = coordonnée N. En MN95 (EPSG:2056) :
E = 2 000 000 + 100 × RELI[0:4], N = 1 000 000 + 100 × RELI[4:8].

Protection des données (OFS) : les valeurs de 1 à 3 habitants sont publiées
regroupées sous la valeur 3. Une case à 3 est donc marquée `masque` : elle compte
pour 1 à 3 personnes (voir cascadelab/engine/personnes.py).

L'année la plus récente est lue dans la configuration de la couche (`timestamps`) :
aucune année n'est codée en dur.
"""

from __future__ import annotations

import json
import logging
import math
import time
import urllib.parse
import urllib.request
from collections.abc import Iterator
from typing import Any

from cascadelab.core.geo import EARTH_RADIUS_M, Zone, lv95_to_wgs84
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.sources.base import SourceRequest, register

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "api": "https://api3.geo.admin.ch/rest/services/api/MapServer",
    "layer": "ch.bfs.volkszaehlung-bevoelkerungsstatistik_einwohner",
    "year": None,  # None = année la plus récente publiée
    "page": 200,  # le service rend au plus ~200 résultats par appel
    "user_agent": "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)",
    "timeout_s": 60,
    "pause_s": 0.2,  # politesse envers le service public
    "file": "hectares.json",
}

MASKED_VALUE = 3  # OFS : 1 à 3 habitants publiés sous la valeur 3
HECTARE_M = 100


def reli_to_lv95(reli: int) -> tuple[float, float]:
    """Coin sud-ouest (E, N) en MN95 d'un hectare identifié par son RELI."""
    s = f"{int(reli):08d}"
    return 2_000_000 + 100 * int(s[:4]), 1_000_000 + 100 * int(s[4:])


def zone_bbox(zone: Zone) -> tuple[float, float, float, float]:
    """(ouest, sud, est, nord) en WGS84 autour de la zone (cercle ou contour)."""
    bbox = zone.bbox()
    if bbox is not None:
        return bbox
    if zone.is_circle:
        assert zone.lat is not None and zone.lon is not None and zone.radius_m is not None
        dlat = math.degrees(zone.radius_m / EARTH_RADIUS_M)
        dlon = dlat / math.cos(math.radians(zone.lat))
        return zone.lon - dlon, zone.lat - dlat, zone.lon + dlon, zone.lat + dlat
    raise ValueError("Zone sans cercle ni contour : impossible de borner la population.")


@register("ofs")
class OfsSource:
    name = "ofs"

    def __init__(self, settings: dict[str, Any] | None = None):
        self.settings = {**DEFAULTS, **(settings or {})}

    def _get(self, url: str) -> Any:
        s = self.settings
        req = urllib.request.Request(url, headers={"User-Agent": s["user_agent"]})
        with urllib.request.urlopen(req, timeout=s["timeout_s"]) as resp:
            data = json.loads(resp.read())
        time.sleep(s["pause_s"])
        return data

    def latest_year(self) -> str:
        conf = self._get(f"{self.settings['api']}/layersConfig?lang=fr")
        return max(conf[self.settings["layer"]]["timestamps"])

    def fetch(self, req: SourceRequest) -> None:
        if Layer.POPULATION not in req.layers:
            return
        s = self.settings
        year = str(s["year"] or self.latest_year())
        west, south, east, north = zone_bbox(req.zone_for(Layer.POPULATION))
        cells: dict[int, int] = {}
        offset = 0
        while True:
            query = urllib.parse.urlencode(
                {
                    "geometryType": "esriGeometryEnvelope",
                    "geometry": f"{west},{south},{east},{north}",
                    "sr": 4326,
                    "layers": f"all:{s['layer']}",
                    "tolerance": 0,
                    "returnGeometry": "false",
                    "timeInstant": year,
                    "offset": offset,
                }
            )
            results = self._get(f"{s['api']}/identify?{query}").get("results", [])
            # les pages se chevauchent d'un résultat : on dédoublonne par RELI
            new = {int(r["attributes"]["reli"]): int(r["attributes"]["number"]) for r in results}
            if not set(new) - set(cells):
                break
            cells.update(new)
            offset += s["page"]
        req.raw_dir.mkdir(parents=True, exist_ok=True)
        out = {"year": year, "layer": s["layer"], "cells": cells}
        (req.raw_dir / s["file"]).write_text(json.dumps(out), encoding="utf-8")
        log.info("OFS : %d hectares habités (année %s)", len(cells), year)

    def parse(self, req: SourceRequest) -> Iterator[Node]:
        if Layer.POPULATION not in req.layers:
            return
        path = req.raw_dir / self.settings["file"]
        if not path.exists():
            log.warning("OFS : %s absent. Lancer `cascadelab fetch` en ligne.", path)
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        zone = req.zone_for(Layer.POPULATION)
        for reli, habitants in sorted(data["cells"].items()):
            e, n = reli_to_lv95(int(reli))
            lon, lat = lv95_to_wgs84(e + HECTARE_M / 2, n + HECTARE_M / 2)
            if not zone.contains(lon, lat):
                continue
            yield Node(
                id=f"ofs/{reli}",
                layer=Layer.POPULATION,
                kind="hectare",
                lon=lon,
                lat=lat,
                # nom distinct par case : sinon le dédoublonnage (même type, < 100 m)
                # fusionnerait des hectares voisins
                name=f"Hectare {reli}",
                source=self.name,
                attrs={
                    "habitants": int(habitants),
                    "masque": int(habitants) == MASKED_VALUE,
                    "reli": int(reli),
                    "e_sw": e,
                    "n_sw": n,
                    "annee": int(data["year"]),
                    "origine": "donnee",
                },
            )
