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


def build_query(kinds: dict[str, list[str]], zone: Zone, timeout_s: int = 90) -> str:
    """Requête Overpass QL pour tous les types de sites d'une couche dans une zone."""
    if zone.is_circle:
        header = ""
        where = f"(around:{zone.radius_m:.0f},{zone.lat},{zone.lon})"
    else:
        header = f'area["name"="{zone.osm_name}"]["admin_level"="{zone.admin_level}"]->.zone;\n'
        where = "(area.zone)"
    lines = [f"  nwr{_filter_ql(tag)}{where};" for tags in kinds.values() for tag in tags]
    return (
        f"[out:json][timeout:{timeout_s}];\n" + header + "(\n" + "\n".join(lines) + "\n);\n"
        "out center tags;\n"
    )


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


def parse_elements(
    data: dict[str, Any],
    layer: Layer,
    kinds: dict[str, list[str]],
    keep_tags: Iterable[str] = (),
) -> Iterator[Node]:
    keep = set(keep_tags)
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        kind = classify(tags, kinds)
        coords = _coords(el)
        if kind is None or coords is None:
            continue
        lon, lat = coords
        attrs: dict[str, object] = {k: v for k, v in tags.items() if k in keep}
        attrs["osm_type"] = el["type"]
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
            return _post(url, query, user_agent, timeout_s, retries)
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

    def fetch(self, req: SourceRequest) -> None:
        req.raw_dir.mkdir(parents=True, exist_ok=True)
        s = self.settings
        for layer in req.layers:
            query = build_query(self._kinds(layer), req.zone_for(layer), s["timeout_s"])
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
