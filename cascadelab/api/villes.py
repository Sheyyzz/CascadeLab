"""Choix de la ville depuis la carte (onglet « Ville » du panneau de gauche).

1. `chercher` : communes suisses dont le nom commence comme le texte tapé, d'après la
   recherche officielle de swisstopo (geo.admin.ch, communes `gg25`), plus les villes
   déjà préparées sur cette machine.
2. `Preparation` : pour une commune choisie, écrit `cities/<ville>.yaml` (nom officiel
   de la commune, swissBOUNDARIES3D) puis lance, en arrière-plan, les mêmes étapes que
   la ligne de commande : `fetch --zone ville`, `liens`, `build`. La carte suit
   l'avancement et s'ouvre sur la ville quand c'est fini.

Le nom officiel de la commune sert à trouver son contour dans OSM (comme `osm_area`
dans cities/lausanne.yaml). Rien d'autre n'est propre à la ville.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from typing import Any

from cascadelab.core.config import CITIES_DIR, available_cities, load_city

log = logging.getLogger(__name__)

API = "https://api3.geo.admin.ch/rest/services/api"
SEARCH = f"{API}/SearchServer"
COMMUNE = f"{API}/MapServer/ch.swisstopo.swissboundaries3d-gemeinde-flaeche.fill"
USER_AGENT = "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)"
ETAPES = ["Sites (fetch)", "Liens", "Graphe (build)"]


def _get(url: str, params: dict[str, Any]) -> Any:
    full = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read()
    try:
        return json.loads(raw)
    except ValueError as e:
        extrait = raw[:120].decode("utf-8", "replace").strip()
        raise ValueError(f"swisstopo a renvoyé autre chose que du JSON : {extrait!r}") from e


def slug_of(name: str) -> str:
    """« Genève » → geneve, « La Chaux-de-Fonds » → la-chaux-de-fonds."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def zone_prete(slug: str) -> str | None:
    """Zone déjà préparée d'une ville (celle du dernier fetch), sinon None."""
    from cascadelab.pipeline.run import active_zone, data_dir

    zone = active_zone(slug)
    nodes = data_dir() / "processed" / slug / zone / "nodes.geojson"
    return zone if nodes.exists() else None


def villes_pretes() -> list[dict[str, Any]]:
    out = []
    for slug in available_cities():
        zone = zone_prete(slug)
        if zone:
            out.append({"city": slug, "nom": load_city(slug).get("name", slug), "zone": zone})
    return out


def chercher(texte: str) -> list[dict[str, Any]]:
    """Communes suisses pour le texte tapé (au plus 8), via la recherche swisstopo."""
    texte = texte.strip()
    if len(texte) < 2:
        return []
    try:
        data = _get(
            SEARCH,
            {"searchText": texte, "type": "locations", "origins": "gg25", "sr": 4326, "limit": 8},
        )
    except OSError as e:  # réseau coupé, swisstopo injoignable (ValueError : pas du JSON)
        raise ValueError(f"Recherche swisstopo injoignable ({e})") from e
    out: dict[int, dict[str, Any]] = {}
    for r in data.get("results", []):
        a = r.get("attrs", {})
        label = re.sub(r"<[^>]+>", "", a.get("label", ""))  # « Genève (GE) »
        bfs = int(a["featureId"])
        out.setdefault(bfs, {"bfs": bfs, "label": label})  # « Genf » = même commune
    return list(out.values())


def commune(bfs: int) -> str:
    """Nom officiel de la commune (swissBOUNDARIES3D, attribut gemname), ex. « Zürich »."""
    data = _get(f"{COMMUNE}/{int(bfs)}", {"returnGeometry": "false"})
    return str(data["feature"]["attributes"]["gemname"])


def ecrire_ville(bfs: int) -> str:
    """Écrit cities/<ville>.yaml pour la commune (gardé s'il existe déjà) ; renvoie le slug."""
    name = commune(bfs)
    slug = slug_of(name)
    path = CITIES_DIR / f"{slug}.yaml"
    if not path.exists():
        path.write_text(
            f"# {name}, ajoutée depuis la carte (commune OFS n° {int(bfs)}).\n"
            "# Même principe que cities/lausanne.yaml : seul ce fichier est propre à la ville.\n\n"
            f"name: {json.dumps(name, ensure_ascii=False)}\n"
            f"slug: {slug}\n"
            f"osm_area: {{name: {json.dumps(name, ensure_ascii=False)}, admin_level: 8}}\n",
            encoding="utf-8",
        )
    return slug


class Preparation:
    """Une préparation de ville à la fois, en arrière-plan ; la carte suit `etat()`."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._etat: dict[str, Any] = {"etat": "libre"}

    def etat(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._etat)

    def _maj(self, **kw: Any) -> None:
        with self._lock:
            self._etat.update(kw)

    def lancer(self, bfs: int) -> dict[str, Any]:
        with self._lock:
            if self._etat["etat"] == "en cours":
                raise ValueError("Une ville est déjà en préparation.")
            # debut : heure de départ (secondes), la carte affiche le temps écoulé
            self._etat = {"etat": "en cours", "etape": 0, "etapes": ETAPES, "debut": time.time()}
        threading.Thread(target=self._travail, args=(int(bfs),), daemon=True).start()
        return self.etat()

    def _travail(self, bfs: int) -> None:
        # dernier message du journal de cette préparation (« OSM · énergie : requête
        # Overpass en cours… »), montré sous l'étape sur la carte
        suivi = _Suivi(self, threading.get_ident())
        logging.getLogger().addHandler(suivi)
        try:
            self._etapes(bfs)
        finally:
            logging.getLogger().removeHandler(suivi)

    def _etapes(self, bfs: int) -> None:
        from cascadelab.graph.build import build_graph
        from cascadelab.pipeline.run import fetch_city, link_city

        etape = "Nom officiel de la commune (swisstopo)"
        try:
            slug = ecrire_ville(bfs)
            conf = load_city(slug)
            self._maj(city=slug, nom=conf.get("name", slug), zone="ville")
            for i, faire in enumerate((fetch_city, link_city, build_graph)):
                etape = ETAPES[i]  # nommée dans le message d'erreur
                self._maj(etape=i, detail="")
                log.info("Préparation de %s : étape %d/%d, %s", slug, i + 1, len(ETAPES), etape)
                faire(conf, "ville")
            self._maj(etat="prête", etape=len(ETAPES))
            log.info("Préparation de %s terminée : la carte s'ouvre sur la ville", slug)
        except Exception as e:  # noqa: BLE001 — l'erreur est montrée sur la carte
            log.exception("Préparation de la ville échouée (%s)", etape)
            self._maj(etat="erreur", message=f"{etape} : {e or type(e).__name__}")


class _Suivi(logging.Handler):
    """Recopie dans l'état de la préparation les messages du fil qui la fait tourner."""

    def __init__(self, prep: Preparation, thread: int) -> None:
        super().__init__(logging.INFO)
        self.prep, self.thread = prep, thread

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread == self.thread:
            self.prep._maj(detail=record.getMessage()[:160])
