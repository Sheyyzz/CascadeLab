"""Liste officielle des hôpitaux suisses (OFSP, « Chiffres-clés des hôpitaux suisses »).

Ce n'est pas une source de sites (elle n'a pas de coordonnées) : c'est une liste de
référence qui sert à **vérifier** les sites OSM tagués hôpital
(`cascadelab/pipeline/clean/verif_hopitaux.py`).

Publication annuelle de l'OFSP sur opendata.swiss (un jeu par année,
`kennzahlen-der-schweizer-spitaler-<année>`). Le jeu le plus récent est trouvé par
l'API CKAN d'opendata.swiss : aucune année n'est codée en dur. Licence « BY-ASK »
(usage commercial sur autorisation) ; le fichier autorise la reproduction partielle
avec mention de la source. Voir docs/sources.md.

Feuilles lues dans le fichier XLSX (noms suffixés par l'année, reconnus par leurs
colonnes) :
- établissements : une ligne par établissement, colonne `Typ` = typologie des
  hôpitaux de l'OFS (version 5.3, 2022) ;
- sites (`Standorte_…`) : une ligne par site géographique, avec son adresse ;
- `Typologie` : libellés des codes K111 … K235.

Comme le jeu OFEN, le fichier est national : téléchargé une fois dans
`data/raw/_commun/ofsp/`.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "ckan_api": "https://ckan.opendata.swiss/api/3/action/package_search",
    "organization": "bundesamt-fur-gesundheit-bag",
    "dataset_prefix": "kennzahlen-der-schweizer-spitaler-",
    # Ressource « Données » du jeu (les autres sont des PDF et des séries temporelles)
    "resource_title_fr": "Données",
    "url": None,  # forcer un fichier précis au lieu de chercher le plus récent
    "file": "chiffres_cles_hopitaux.xlsx",
    "user_agent": "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)",
    "timeout_s": 120,
    "refresh": False,
}

ESTABLISHMENT_COLS = {"Inst", "Adr", "Ort", "Typ"}
SITE_COLS = {"Inst", "Standort", "Adr_Standort", "Ort_Standort"}


@dataclass(frozen=True)
class HospitalSite:
    """Un site géographique d'un établissement hospitalier de la liste OFSP."""

    establishment: str  # nom de l'établissement (Inst)
    canton: str
    name: str  # nom du site (Standort)
    address: str  # rue et numéro, ex. « Rue du Bugnon 21 »
    locality: str  # NPA et localité, ex. « 1011 Lausanne »
    type_code: str  # typologie OFS, ex. « K111 »
    type_label: str
    year: int | None


def is_general_hospital(type_code: str) -> bool:
    """Typologie OFS : K1xx = hôpitaux de soins généraux, K2xx = cliniques spécialisées."""
    return type_code.startswith("K1")


def _get_json(url: str, user_agent: str, timeout_s: int) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read())


def _title_fr(resource: dict[str, Any]) -> str:
    t = resource.get("title") or {}
    return (t.get("fr") or "") if isinstance(t, dict) else str(t)


def latest_dataset(packages: list[dict[str, Any]], prefix: str) -> dict[str, Any]:
    """Jeu le plus récent : suffixe d'année le plus grand dans le nom du jeu."""
    years = {}
    for p in packages:
        suffix = p.get("name", "").removeprefix(prefix)
        if p.get("name", "").startswith(prefix) and suffix.isdigit():
            years[int(suffix)] = p
    if not years:
        raise ValueError(f"Aucun jeu « {prefix}<année> » trouvé sur opendata.swiss")
    return years[max(years)]


def data_resource_url(package: dict[str, Any], title_fr: str) -> str:
    for r in package.get("resources", []):
        if (r.get("format") or "").upper() in ("XLS", "XLSX") and _title_fr(r).startswith(title_fr):
            return r.get("download_url") or r["url"]
    raise ValueError(f"Pas de ressource « {title_fr} » dans le jeu {package.get('name')}")


class OfspHospitals:
    name = "ofsp"

    def __init__(self, settings: dict[str, Any] | None = None):
        self.settings = {**DEFAULTS, **(settings or {})}

    def path(self, shared_dir: Path) -> Path:
        return shared_dir / self.name / self.settings["file"]

    def find_url(self) -> str:
        s = self.settings
        if s["url"]:
            return s["url"]
        query = urllib.parse.urlencode(
            {"fq": f"organization:{s['organization']}", "q": s["dataset_prefix"], "rows": 100}
        )
        data = _get_json(f"{s['ckan_api']}?{query}", s["user_agent"], s["timeout_s"])
        package = latest_dataset(data["result"]["results"], s["dataset_prefix"])
        log.info("OFSP : jeu le plus récent = %s", package["name"])
        return data_resource_url(package, s["resource_title_fr"])

    def fetch(self, shared_dir: Path) -> Path:
        dest = self.path(shared_dir)
        if dest.exists() and not self.settings["refresh"]:
            log.info("OFSP : fichier déjà présent (%s), pas de téléchargement", dest)
            return dest
        url = self.find_url()
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": self.settings["user_agent"]})
        with urllib.request.urlopen(req, timeout=self.settings["timeout_s"]) as resp:
            data = resp.read()
        if data[:4] != b"PK\x03\x04":
            raise ValueError("Réponse inattendue de l'OFSP (pas un fichier XLSX)")
        dest.write_bytes(data)
        (dest.parent / "source.json").write_text(
            json.dumps({"url": url}, ensure_ascii=False), encoding="utf-8"
        )
        return dest

    def load(self, shared_dir: Path) -> list[HospitalSite]:
        return read_sites(self.path(shared_dir))


def _rows(ws: Any) -> tuple[list[str], list[dict[str, Any]]]:
    it = ws.iter_rows(values_only=True)
    header = [str(c) if c is not None else "" for c in next(it, ())]
    return header, [dict(zip(header, r, strict=False)) for r in it if any(c is not None for c in r)]


def _clean(v: Any) -> str:
    """Texte d'une cellule ; « #N/A » (formule Excel sans résultat) = vide."""
    if v is None or str(v).strip() == "#N/A":
        return ""
    return " ".join(str(v).split())


def read_sites(path: Path) -> list[HospitalSite]:
    """Sites de la liste OFSP, avec le type OFS de leur établissement."""
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    establishments: list[dict[str, Any]] = []
    sites: list[dict[str, Any]] = []
    labels: dict[str, str] = {}
    for ws in wb.worksheets:
        header, rows = _rows(ws)
        cols = set(header)
        if SITE_COLS <= cols:
            sites = rows
        elif ESTABLISHMENT_COLS <= cols:
            establishments = rows
        elif ws.title.lower().startswith("typolog"):
            for row in ws.iter_rows(values_only=True):
                if row and isinstance(row[0], str) and row[0].startswith("K") and len(row) > 2:
                    labels[row[0]] = _clean(row[2])  # colonne FR
    wb.close()
    if not establishments:
        raise ValueError(f"{path} : feuille des établissements introuvable")

    def key(r: dict[str, Any]) -> tuple[str, str, str]:
        return _clean(r.get("Inst")), _clean(r.get("Adr")), _clean(r.get("Ort"))

    by_key = {key(e): e for e in establishments}
    out: list[HospitalSite] = []
    listed: set[tuple[str, str, str]] = set()

    def site(e: dict[str, Any], name: Any, adr: Any, ort: Any, canton: Any) -> HospitalSite:
        code = _clean(e.get("Typ"))
        year = e.get("JAHR")
        return HospitalSite(
            establishment=_clean(e.get("Inst")),
            canton=_clean(canton or e.get("KT")),
            name=_clean(name) or _clean(e.get("Inst")),
            address=_clean(adr),
            locality=_clean(ort),
            type_code=code,
            type_label=labels.get(code, ""),
            year=int(year) if isinstance(year, int | float) else None,
        )

    for s in sites:
        e = by_key.get(key(s))
        if e is None:
            log.warning("OFSP : site sans établissement correspondant : %s", s.get("Standort"))
            continue
        listed.add(key(s))
        out.append(
            site(
                e,
                s.get("Standort"),
                s.get("Adr_Standort"),
                s.get("Ort_Standort"),
                s.get("KT_Standort"),
            )
        )
    # Un établissement sans ligne de site : son adresse est celle de son unique site
    for k, e in by_key.items():
        if k not in listed:
            out.append(site(e, e.get("Inst"), e.get("Adr"), e.get("Ort"), e.get("KT")))
    return out
