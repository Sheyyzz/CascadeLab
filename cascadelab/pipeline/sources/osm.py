"""Source OpenStreetMap, via l'API Overpass.

Récupère les sites des couches demandées (énergie, santé et secours, puis eau à
l'étape 2) dans la zone voulue : le quartier de démo (cercle) ou toute la ville
(zone administrative OSM). Les types de sites et leurs tags OSM sont définis
dans `config/osm_tags.yaml`, pas dans le code.

Données brutes : `<raw_dir>/<couche>.json` (réponse Overpass telle quelle).
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml

from cascadelab.core.config import CONFIG_DIR
from cascadelab.core.geo import Zone
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.sources.base import SourceRequest, register

log = logging.getLogger(__name__)

DEFAULTS = {
    # Essayés dans l'ordre : si un serveur reste indisponible, on passe au suivant.
    # Liste des serveurs publics : https://wiki.openstreetmap.org/wiki/Overpass_API
    "overpass_urls": [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.private.coffee/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
    ],
    # Les serveurs Overpass filtrent les clients anonymes depuis 2026 : le User-Agent
    # doit nommer l'application et un moyen de la joindre (règles des services OSM).
    "user_agent": "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)",
    "timeout_s": 90,
    "retries": 2,
}


def load_tag_config(path: Path | None = None) -> dict[str, Any]:
    with (path or CONFIG_DIR / "osm_tags.yaml").open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _filter_ql(tag: str) -> str:
    key, _, value = tag.partition("=")
    return f'["{key}"="{value}"]' if value else f'["{key}"]'


def build_query(
    kinds: dict[str, list[str]],
    zone: Zone,
    timeout_s: int = 90,
    outline_kinds: Iterable[str] = (),
) -> str:
    """Requête Overpass QL pour tous les types de sites d'une couche dans une zone.

    Pour les types de `outline_kinds` (ex. hôpitaux), le contour des surfaces OSM
    (chemins et relations) est demandé en plus, avec `out geom` : il sert à
    reconnaître le site d'une liste officielle (`clean/verif_hopitaux.py`).
    """
    bbox = zone.bbox()
    if zone.is_circle:
        header = ""
        where = f"(around:{zone.radius_m:.0f},{zone.lat},{zone.lon})"
    elif bbox is not None:
        # Contour connu : rectangle englobant (élargi de la marge), puis tri exact par
        # `Zone.contains` à la lecture (dans la commune, ou à moins de la marge du bord).
        header = ""
        west, south, east, north = bbox
        where = f"({south:.6f},{west:.6f},{north:.6f},{east:.6f})"
    else:
        pays, dans = _pays(zone)
        nom = f'area["name"="{zone.osm_name}"]["admin_level"="{zone.admin_level}"]'
        header = pays + f"{nom}{dans}->.zone;\n"
        where = "(area.zone)"
    lines = [f"  nwr{_filter_ql(tag)}{where};" for tags in kinds.values() for tag in tags]
    query = (
        f"[out:json][timeout:{timeout_s}];\n" + header + "(\n" + "\n".join(lines) + "\n)->.sites;\n"
        ".sites out center tags;\n"
    )
    outline = [
        f"  {t}.sites{_filter_ql(tag)};"
        for kind in outline_kinds
        for tag in kinds.get(kind, [])
        for t in ("way", "rel")
    ]
    if outline:
        query += "(\n" + "\n".join(outline) + "\n);\nout geom;\n"
    return query


BOUNDARY_FILE = "contour.json"


def _pays(zone: Zone) -> tuple[str, str]:
    """Filtre Overpass sur le pays de la zone (frontière nationale OSM, admin_level 2,
    clé ISO3166-1) : (ligne qui définit l'aire `.pays`, filtre à ajouter à la requête)."""
    if not zone.country:
        return "", ""
    return f'area["ISO3166-1"="{zone.country}"]["admin_level"="2"]->.pays;\n', "(area.pays)"


def build_boundary_query(zone: Zone, timeout_s: int = 90) -> str:
    """Requête Overpass QL du contour de la zone administrative (relation OSM)."""
    pays, dans = _pays(zone)
    return (
        f"[out:json][timeout:{timeout_s}];\n"
        + pays
        + f'rel["boundary"="administrative"]["name"="{zone.osm_name}"]'
        f'["admin_level"="{zone.admin_level}"]{dans};\n'
        "out geom;\n"
    )


def parse_boundary(data: dict[str, Any], zone: Zone) -> list[list[list[tuple[float, float]]]]:
    """Polygones (lon, lat) de la commune, d'après la réponse de `build_boundary_query`.

    Les chemins `outer` de la relation sont assemblés en anneaux (`_close_rings`). Une
    commune en plusieurs morceaux (enclaves) donne plusieurs polygones. Si le nom et le
    niveau désignent plusieurs relations, on s'arrête : la zone serait ambiguë.
    """
    rels = [el for el in data.get("elements", []) if el.get("type") == "relation"]
    if not rels:
        raise ValueError(
            f"Contour introuvable dans OSM : boundary=administrative, name={zone.osm_name!r}, "
            f"admin_level={zone.admin_level}"
        )
    if len(rels) > 1:
        ids = ", ".join(str(el["id"]) for el in rels)
        raise ValueError(
            f"Plusieurs communes OSM nommées {zone.osm_name!r} au niveau {zone.admin_level} "
            f"(relations {ids}) : préciser osm_area dans cities/<ville>.yaml."
        )
    shapes = outlines({"elements": rels})
    polygons = shapes.get(f"relation/{rels[0]['id']}")
    if not polygons:
        raise ValueError(f"Contour OSM de {zone.osm_name!r} incomplet (anneaux non fermés)")
    return polygons


def _matches(tags: dict[str, str], tag: str) -> bool:
    key, _, value = tag.partition("=")
    return key in tags and (not value or tags[key] == value)


def classify(tags: dict[str, str], kinds: dict[str, list[str]]) -> str | None:
    """Type de site d'un élément OSM (premier type dont un filtre correspond)."""
    for kind, filters in kinds.items():
        if any(_matches(tags, f) for f in filters):
            return kind
    return None


def _coords(element: dict[str, Any]) -> tuple[float, float] | None:
    if "lat" in element and "lon" in element:
        return float(element["lon"]), float(element["lat"])
    center = element.get("center")
    if center:
        return float(center["lon"]), float(center["lat"])
    return None


def _close_rings(segments: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    """Assemble les chemins `outer` d'un multipolygone en anneaux fermés (bout à bout)."""
    rings, open_ = [], [list(s) for s in segments if len(s) >= 2]
    while open_:
        ring = open_.pop(0)
        changed = True
        while ring[0] != ring[-1] and changed:
            changed = False
            for i, seg in enumerate(open_):
                if seg[0] == ring[-1]:
                    ring += seg[1:]
                elif seg[-1] == ring[-1]:
                    ring += seg[::-1][1:]
                else:
                    continue
                open_.pop(i)
                changed = True
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append(ring)
    return rings


def outlines(data: dict[str, Any]) -> dict[str, list[list[list[tuple[float, float]]]]]:
    """Contours (liste de polygones, en lon/lat) des éléments rendus avec `out geom`."""
    out: dict[str, list[list[list[tuple[float, float]]]]] = {}
    for el in data.get("elements", []):
        key = f"{el['type']}/{el['id']}"
        if el["type"] == "way" and el.get("geometry"):
            ring = [(p["lon"], p["lat"]) for p in el["geometry"]]
            if len(ring) >= 4 and ring[0] == ring[-1]:
                out[key] = [[ring]]
        elif el["type"] == "relation" and el.get("members"):
            outer = [
                [(p["lon"], p["lat"]) for p in m["geometry"]]
                for m in el["members"]
                if m.get("type") == "way" and m.get("role") in ("outer", "") and m.get("geometry")
            ]
            rings = _close_rings(outer)
            if rings:
                out[key] = [[r] for r in rings]
    return out


OUTLINE_KEY = "_outline"  # attribut interne, retiré avant l'écriture des fichiers

# Seuil du jeu OFEN (installations « d'une tension nominale supérieure à 36 kV »,
# voir ofen.py) : un poste OSM au-dessus est classé comme les postes OFEN.
SEUIL_HT_V = 36_000
TENSION_HT = "> 36 kV"
RESEAU_TRACTION = "traction"  # poste du chemin de fer, hors réseau public 50 Hz


def haute_tension(tags: dict[str, Any]) -> bool:
    """Le poste OSM est-il déjà marqué > 36 kV par ses propres tags ?

    - `voltage` : en volts, plusieurs valeurs séparées par « ; » pour un poste qui
      transforme (ex. « 132000;16000 ») ; une valeur > 36 000 V suffit.
    - `substation=transmission` : poste du réseau de transport, en Suisse le réseau
      220/380 kV de Swissgrid (niveau de réseau 1).
    Aucune déduction par le nom. Voir docs/liens-automatiques.md.
    """
    if tags.get("substation") == "transmission":
        return True
    volts = []
    for v in str(tags.get("voltage") or "").split(";"):
        try:
            volts.append(float(v.strip()))
        except ValueError:
            continue  # valeur non numérique (« medium », vide…) : ignorée
    return any(v > SEUIL_HT_V for v in volts)


def traction(tags: dict[str, Any]) -> bool:
    """Le poste OSM alimente-t-il un chemin de fer plutôt que le réseau public 50 Hz ?

    - `substation=traction` : poste qui alimente un chemin de fer (wiki OSM,
      Key:substation ; wiki inaccessible depuis le cloud, non cité mot à mot).
    - `frequency` renseigné sans 50 Hz : en Suisse 16,7 Hz (réseau CFF), 0 pour le
      courant continu des trams. Ce réseau est séparé du réseau public : un tel poste
      n'alimente ni quartier ni hôpital. Il reste dans le graphe, marqué
      `reseau: traction`, et les règles des sites civils l'excluent.
    Pas de déduction par le nom ni par l'exploitant.
    """
    if tags.get("substation") == "traction":
        return True
    freqs = []
    for v in str(tags.get("frequency") or "").split(";"):
        try:
            freqs.append(float(v.strip()))
        except ValueError:
            continue
    return bool(freqs) and 50.0 not in freqs


def parse_elements(
    data: dict[str, Any],
    layer: Layer,
    kinds: dict[str, list[str]],
    keep_tags: Iterable[str] = (),
) -> Iterator[Node]:
    keep = set(keep_tags)
    shapes = outlines(data)
    seen: set[str] = set()
    for el in data.get("elements", []):
        if "geometry" in el or ("members" in el and "center" not in el):
            continue  # sortie `out geom` : contour seulement, le site vient de `out center`
        if f"{el['type']}/{el['id']}" in seen:
            continue
        seen.add(f"{el['type']}/{el['id']}")
        tags = el.get("tags") or {}
        kind = classify(tags, kinds)
        coords = _coords(el)
        if kind is None or coords is None:
            continue
        lon, lat = coords
        attrs: dict[str, object] = {k: v for k, v in tags.items() if k in keep}
        attrs["osm_type"] = el["type"]
        if kind == "substation" and traction(tags):
            attrs["reseau"] = RESEAU_TRACTION  # exclu des règles des sites civils
        if kind == "substation" and haute_tension(tags):
            attrs["tension"] = TENSION_HT  # même catégorie que les postes OFEN
        shape = shapes.get(f"{el['type']}/{el['id']}")
        if shape:
            attrs[OUTLINE_KEY] = shape
        yield Node(
            id=f"osm:{el['type']}/{el['id']}",
            layer=layer,
            kind=kind,
            lon=lon,
            lat=lat,
            name=tags.get("name"),
            source="osm",
            attrs=attrs,
        )


def _post(url: str, query: str, user_agent: str, timeout_s: int, retries: int) -> bytes:
    body = urllib.parse.urlencode({"data": query}).encode()
    headers = {
        "User-Agent": user_agent,
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
    }
    req = urllib.request.Request(url, data=body, headers=headers)
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout_s + 15) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            # 429 : trop de requêtes, 5xx : serveur surchargé -> on réessaie
            if e.code not in (429, 502, 503, 504) or attempt == retries:
                raise
            reason = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == retries:
                raise
            reason = str(getattr(e, "reason", e))
        wait = 10 * 2**attempt
        log.warning(
            "Overpass indisponible (%s), nouvel essai dans %d s (%d/%d)",
            reason,
            wait,
            attempt + 1,
            retries,
        )
        time.sleep(wait)
    raise RuntimeError("inaccessible")  # pragma: no cover


def _post_any(urls: list[str], query: str, user_agent: str, timeout_s: int, retries: int) -> bytes:
    """Essaie chaque serveur Overpass dans l'ordre et renvoie la première réponse."""
    last: Exception | None = None
    for i, url in enumerate(urls):
        try:
            raw = _post(url, query, user_agent, timeout_s, retries)
            # serveur surchargé : certains répondent 200 avec une page HTML d'erreur
            if raw.lstrip()[:1] == b"{":
                return raw
            extrait = raw[:200].decode("utf-8", "replace").strip()
            last = ValueError(f"Overpass a renvoyé autre chose que du JSON : {extrait!r}")
            log.warning("Réponse Overpass invalide (%s) : %s", url, extrait[:80])
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
        if i + 1 < len(urls):
            host = urllib.parse.urlparse(urls[i + 1]).hostname
            log.warning("Serveur indisponible, passage au serveur de secours %s", host)
    assert last is not None
    raise last


@register("osm")
class OsmSource:
    name = "osm"

    def __init__(self, settings: dict[str, Any] | None = None, tag_config_path: Path | None = None):
        self.settings = {**DEFAULTS, **(settings or {})}
        self.tag_config = load_tag_config(tag_config_path)

    def _kinds(self, layer: Layer) -> dict[str, list[str]]:
        kinds = self.tag_config.get(layer.value)
        if not kinds:
            raise ValueError(f"Aucun tag OSM défini pour la couche {layer.value!r}")
        return kinds

    def fetch_boundary(self, zone: Zone, raw_dir: Path) -> None:
        """Télécharge le contour de la zone administrative dans `raw_dir/contour.json`."""
        raw_dir.mkdir(parents=True, exist_ok=True)
        s = self.settings
        query = build_boundary_query(zone, s["timeout_s"])
        log.info("OSM · contour de %s : requête Overpass en cours…", zone.osm_name)
        raw = _post_any(s["overpass_urls"], query, s["user_agent"], s["timeout_s"], s["retries"])
        json.loads(raw)  # vérifie que c'est du JSON
        (raw_dir / BOUNDARY_FILE).write_bytes(raw)

    def load_boundary(self, zone: Zone, raw_dir: Path) -> Zone:
        """La zone avec son contour, relu depuis `raw_dir/contour.json`."""
        data = json.loads((raw_dir / BOUNDARY_FILE).read_text(encoding="utf-8"))
        return zone.with_outline(parse_boundary(data, zone))

    def fetch(self, req: SourceRequest) -> None:
        req.raw_dir.mkdir(parents=True, exist_ok=True)
        s = self.settings
        for layer in req.layers:
            outline_kinds = self.tag_config.get("outline_kinds", [])
            query = build_query(
                self._kinds(layer), req.zone_for(layer), s["timeout_s"], outline_kinds
            )
            log.info("OSM · %s : requête Overpass en cours (jusqu'à 1-2 min)…", layer.value)
            start = time.monotonic()
            urls = s["overpass_urls"]
            raw = _post_any(urls, query, s["user_agent"], s["timeout_s"], s["retries"])
            n = len(json.loads(raw).get("elements", []))  # vérifie que c'est du JSON
            log.info(
                "OSM · %s : %d éléments reçus en %.0f s", layer.value, n, time.monotonic() - start
            )
            (req.raw_dir / f"{layer.value}.json").write_bytes(raw)
            (req.raw_dir / f"{layer.value}.overpassql").write_text(query, encoding="utf-8")

    def parse(self, req: SourceRequest) -> Iterator[Node]:
        keep = self.tag_config.get("keep_tags", [])
        for layer in req.layers:
            path = req.raw_dir / f"{layer.value}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            search = req.zone_for(layer)
            for node in parse_elements(data, layer, self._kinds(layer), keep):
                if req.zone.contains(node.lon, node.lat):
                    yield node
                elif search.contains(node.lon, node.lat):
                    yield replace(node, attrs={**node.attrs, "hors_zone": True})
