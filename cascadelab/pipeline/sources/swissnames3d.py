"""swissNAMES3D (swisstopo) : noms officiels des quartiers suisses, pour nommer les sites.

Jeu national de l'Office fédéral de topographie : noms géographiques de la mensuration
nationale. Données gratuites (OGD swisstopo) : utilisation, diffusion et usage commercial
libres, citation de la source obligatoire (« Office fédéral de topographie swisstopo »).
Conditions : https://www.swisstopo.admin.ch/fr/conditions-dutilisation-geodonnees-et-geoservices-gratuits
Fiche STAC : https://data.geo.admin.ch/api/stac/v0.9/collections/ch.swisstopo.swissnames3d

On lit les noms de lieux habités (classe `TLM_SIEDLUNGSNAME_ZENTRUM` du fichier de points,
un point par nom) de quatre types d'objet, du plus fin au plus large :
`Quartierteil` (sous-quartier), `Quartier`, `Ortsteil`, `Ort` (localité). Le site prend le
plus proche des trois premiers dans sa commune, sinon la localité la plus proche. Exemples
(jeu 2026) : Béthusy, La Sallaz, Chailly (Lausanne) ; Clarens, Territet (Montreux, `Ort`).

L'archive CSV (~33 Mo, LV95) est téléchargée une fois dans `data/raw/_commun/swissnames3d/`.
Ce n'est qu'un libellé : il n'entre dans aucun calcul (voir pipeline/sources/quartiers.py).
"""

from __future__ import annotations

import csv
import io
import logging
import math
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from cascadelab.core.geo import lv95_to_wgs84

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    # Jeu le plus récent (29 avril 2026). Mise à jour annuelle : changer l'année et
    # mettre refresh: true.
    "url": "https://data.geo.admin.ch/ch.swisstopo.swissnames3d/swissnames3d_2026/"
    "swissnames3d_2026_2056.csv.zip",
    "file": "swissnames3d_2026_2056.csv.zip",
    "user_agent": "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)",
    "timeout_s": 300,
    "refresh": False,
}

POINTS_FILE = "swissNAMES3D_PKT.csv"
CLASS = "TLM_SIEDLUNGSNAME_ZENTRUM"
# Type d'objet → rang (gardé en priorité s'il est plus haut). Les trois niveaux sous la
# localité ont le même rang : le site prend le plus proche d'entre eux. Avec un rang par
# niveau, un sous-quartier lointain battait un quartier tout proche, car les points n'ont
# pas de rayon (à Berne, presque tout est `Quartier` : les postes du Wyler, à 150 m du
# point « Wylerholz », prenaient « Waldau », seul `Quartierteil` de la commune, à 2,4 km).
# La localité (`Ort`) ne sert que si la commune n'a aucun de ces noms.
RANKS = {"Quartierteil": 2, "Quartier": 2, "Ortsteil": 2, "Ort": 1}


def path(shared_dir: Path, settings: dict[str, Any] | None = None) -> Path:
    return shared_dir / "swissnames3d" / {**DEFAULTS, **(settings or {})}["file"]


def fetch(shared_dir: Path, settings: dict[str, Any] | None = None) -> None:
    s = {**DEFAULTS, **(settings or {})}
    dest = path(shared_dir, s)
    if dest.exists() and not s["refresh"]:
        log.info("swissNAMES3D : fichier déjà présent (%s), pas de téléchargement", dest)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    log.info("swissNAMES3D : téléchargement du jeu national (~33 Mo)…")
    req = urllib.request.Request(s["url"], headers={"User-Agent": s["user_agent"]})
    with urllib.request.urlopen(req, timeout=s["timeout_s"]) as resp:
        data = resp.read()
    if data[:4] != b"PK\x03\x04":
        raise ValueError("Réponse inattendue pour swissNAMES3D (pas une archive zip)")
    dest.write_bytes(data)


def load(
    shared_dir: Path,
    bbox: tuple[float, float, float, float],
    settings: dict[str, Any] | None = None,
) -> list[dict[str, Any]] | None:
    """Lieux habités du rectangle (ouest, sud, est, nord en WGS84), au format des quartiers
    de quartiers.py : nom, rang, point, rayon infini (le plus proche, sans seuil).
    None si l'archive est absente."""
    p = path(shared_dir, settings)
    if not p.exists():
        return None
    west, south, east, north = bbox
    places, seen = [], set()
    with zipfile.ZipFile(p) as z, z.open(POINTS_FILE) as raw:
        for row in csv.DictReader(io.TextIOWrapper(raw, "utf-8-sig"), delimiter=";"):
            rank = RANKS.get(row["OBJEKTART"])
            if rank is None or row["OBJEKTKLASSE_TLM"] != CLASS:
                continue
            lon, lat = lv95_to_wgs84(float(row["E"]), float(row["N"]))
            if not (west <= lon <= east and south <= lat <= north):
                continue
            key = (row["NAME"], row["E"], row["N"])  # un nom par point (pas de doublon)
            if key in seen:
                continue
            seen.add(key)
            places.append(
                {"name": row["NAME"], "rank": rank, "lon": lon, "lat": lat, "radius": math.inf}
            )
    return places
