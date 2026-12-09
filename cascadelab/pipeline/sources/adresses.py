"""Géocodage d'adresses suisses avec le service officiel de swisstopo.

Service de recherche de geo.admin.ch (`SearchServer`, origine `address`), qui
interroge le Répertoire officiel des adresses de bâtiments (swisstopo, issu de la
mensuration officielle et du RegBL de l'OFS). Conditions : données libres
d'utilisation avec mention de la source (geo.admin.ch). Voir docs/sources.md.

Le service fait une recherche **approchée** : pour « Rue du Bugnon 21 1011 Lausanne »
il propose d'abord « Rue du Bugnon 25 ». On ne garde donc une réponse que si la
rue, le numéro et la localité sont **identiques** à l'adresse demandée (après
normalisation, voir `normalize`). Le NPA n'est pas comparé : une grande institution
peut avoir son propre NPA postal (le CHUV publie « 1011 Lausanne », alors que le
bâtiment du Bugnon 21 est au NPA 1005 dans le répertoire officiel).

Les réponses sont mises en cache dans `data/raw/_commun/adresses/geocodage.json`
(une requête par adresse, une seule fois).
"""

from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "url": "https://api3.geo.admin.ch/rest/services/api/SearchServer",
    "user_agent": "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)",
    "timeout_s": 30,
    "limit": 10,
    "pause_s": 0.2,  # politesse envers le service public
}

_ADDRESS = re.compile(r"^(?P<street>.+?)\s+(?P<number>\d+\s*[a-zA-Z]?(?:\.\d+)?)$")
_LOCALITY = re.compile(r"^(?P<npa>\d{4})\s+(?P<town>.+)$")


def normalize(text: str) -> str:
    """Minuscules, sans accents, apostrophes et tirets unifiés, espaces simples.

    Le fichier des sites de l'OFSP remplace les lettres accentuées par « ? » : ce
    caractère est gardé tel quel et vaut « une lettre quelconque » dans `same_text`.
    """
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[’`´']", "'", t)
    t = re.sub(r"[-‐–]", " ", t)
    return " ".join(t.split())


def same_text(a: str, b: str) -> bool:
    """Égalité après `normalize` ; un « ? » d'un côté accepte n'importe quel caractère."""
    a, b = normalize(a), normalize(b)
    if len(a) != len(b):
        return False
    return all(x == y or x == "?" or y == "?" for x, y in zip(a, b, strict=True))


@dataclass(frozen=True)
class Address:
    street: str
    number: str
    npa: str
    town: str

    @classmethod
    def parse(cls, address: str, locality: str) -> Address | None:
        """« Rue du Bugnon 21 » + « 1011 Lausanne » ; None si le format n'est pas reconnu."""
        a, loc = _ADDRESS.match(address.strip()), _LOCALITY.match(locality.strip())
        if not a or not loc:
            return None
        number = a["number"].replace(" ", "").lower()
        return cls(a["street"], number, loc["npa"], loc["town"])

    def same_building(self, other: Address, compare_npa: bool = False) -> bool:
        return (
            same_text(self.street, other.street)
            and self.number == other.number
            and same_text(self.town, other.town)
            and (not compare_npa or self.npa == other.npa)
        )

    def text(self) -> str:
        return f"{self.street} {self.number}, {self.npa} {self.town}"


def parse_label(label: str) -> Address | None:
    """Libellé du service : « Rue du Bugnon 21 <b>1005 Lausanne</b> »."""
    m = re.match(r"^(?P<addr>.*?)\s*<b>(?P<loc>.*?)</b>", label)
    return Address.parse(m["addr"], m["loc"]) if m else None


class Geocoder:
    def __init__(self, cache_path: Path, settings: dict[str, Any] | None = None, offline=False):
        self.settings = {**DEFAULTS, **(settings or {})}
        self.cache_path = cache_path
        self.offline = offline
        self.cache: dict[str, Any] = {}
        if cache_path.exists():
            self.cache = json.loads(cache_path.read_text(encoding="utf-8"))
        self._dirty = False

    def _search(self, text: str) -> list[dict[str, Any]]:
        s = self.settings
        query = urllib.parse.urlencode(
            {
                "searchText": text,
                "type": "locations",
                "origins": "address",
                "sr": 4326,
                "limit": s["limit"],
            }
        )
        req = urllib.request.Request(f"{s['url']}?{query}", headers={"User-Agent": s["user_agent"]})
        with urllib.request.urlopen(req, timeout=s["timeout_s"]) as resp:
            data = json.loads(resp.read())
        time.sleep(s["pause_s"])
        return [r.get("attrs", {}) for r in data.get("results", [])]

    def locate(self, address: Address) -> tuple[float, float] | None:
        """(lon, lat) du bâtiment à cette adresse exacte, ou None s'il n'est pas trouvé."""
        key = address.text()
        if key not in self.cache:
            if self.offline:
                return None
            # « ? » (lettre perdue dans le fichier OFSP) : on la retire de la recherche
            text = f"{address.street} {address.number} {address.town}".replace("?", " ")
            self.cache[key] = self._search(text)
            self._dirty = True
        for attrs in self.cache[key]:
            found = parse_label(attrs.get("label", ""))
            if found and found.same_building(address):
                return float(attrs["lon"]), float(attrs["lat"])
        return None

    def save(self) -> None:
        if self._dirty:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(
                json.dumps(self.cache, ensure_ascii=False, indent=0), encoding="utf-8"
            )
            self._dirty = False
