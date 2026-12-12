"""Liste officielle des hôpitaux suisses (OFSP, « Chiffres-clés des hôpitaux suisses »).

Ce n'est pas une source de sites (elle n'a pas de coordonnées) : c'est une liste de
référence qui sert à **vérifier** les sites OSM tagués hôpital
(`cascadelab/pipeline/clean/verif_hopitaux.py`).

Elle donne aussi, par établissement, le nombre de lits et les journées de soins,
d'où le nombre moyen de patients hospitalisés présents (`HospitalSite.patients`).

Publication annuelle de l'OFSP sur opendata.swiss (un jeu par année,
`kennzahlen-der-schweizer-spitaler-<année>`). On prend le jeu le plus récent **qui
publie les journées de soins**, trouvé par l'API CKAN d'opendata.swiss : aucune année
n'est codée en dur. L'édition 2024 ne les publie pas (passage au relevé SpiGes, voir
la description de l'OFSP, p. 3) : on prend alors l'édition 2023, pour les lits, les
journées et la liste des sites (une seule édition, pour que les chiffres concordent).
Si aucune édition ne les publie, on garde la plus récente, sans patients. Licence « BY-ASK »
(usage commercial sur autorisation) ; le fichier autorise la reproduction partielle
avec mention de la source. Voir docs/sources.md.

Feuilles lues dans le fichier XLSX (noms suffixés par l'année, reconnus par leurs
colonnes) :
- établissements : une ligne par établissement (entité juridique, parfois sur
  plusieurs sites), colonne `Typ` = typologie des hôpitaux de l'OFS (version 5.3,
  2022), lits `BettenStatA/P/R/B` et journées de soins (`PflegetageT` en 2024,
  `PtageStatMST` en 2023) ; un fichier peut avoir deux années : on lit la plus
  récente ;
- sites (`Standorte_…`) : une ligne par site géographique, avec son adresse et ses
  prestations (`LA_Standort` : « Amb » ambulatoire, « Stat » hospitalisation) ;
- `Typologie` : libellés des codes K111 … K235.

Comme le jeu OFEN, le fichier est national : téléchargé une fois dans
`data/raw/_commun/ofsp/`.
"""

from __future__ import annotations

import calendar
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
    "file": "chiffres_cles_hopitaux.xlsx",
    "user_agent": "CascadeLab/0.1 (+https://github.com/Sheyyzz/CascadeLab)",
    "timeout_s": 120,
    "refresh": False,
}

ESTABLISHMENT_COLS = {"Inst", "Adr", "Ort", "Typ"}
SITE_COLS = {"Inst", "Standort", "Adr_Standort", "Ort_Standort"}
# Journées de soins (traitement hospitalier, sans jour de sortie), tous types
# d'activité : nom de la colonne selon l'édition
PATIENT_DAYS_COLS = ("PflegetageT", "PtageStatMST")
# Lits par type d'activité : soins aigus, psychiatrie, réadaptation, maisons de naissance
BEDS_COLS = ("BettenStatA", "BettenStatP", "BettenStatR", "BettenStatB")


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
    # Chiffres de l'établissement entier (OFSP), None si non publiés
    beds: float | None = None  # lits (moyenne des lits exploités sur l'année)
    patients: float | None = None  # patients présents en moyenne : journées ÷ jours
    # Sites où l'établissement hospitalise (« Stat »), et si ce site-ci en fait partie
    # (None : prestations du site non publiées)
    inpatient_sites: int = 0
    inpatient: bool | None = None

    def patients_here(self) -> tuple[float, bool] | None:
        """Patients présents en moyenne sur ce site : (nombre, exact).

        Aucune répartition entre sites (choix du 12 déc. 2026) :
        - seul site d'hospitalisation de l'établissement → tous ses patients, exact ;
        - site publié sans hospitalisation (« Amb ») → 0, exact ;
        - sinon (un des sites d'hospitalisation, ou prestations non publiées) →
          au plus les patients de l'établissement entier.
        """
        if self.patients is None:
            return None
        if self.inpatient is True and self.inpatient_sites == 1:
            return self.patients, True
        if self.inpatient is False:
            return 0.0, True
        return self.patients, False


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


def datasets_newest_first(packages: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    """Jeux « <prefix><année> », du plus récent au plus ancien.

    Les premiers jeux couvrent deux années (« …-20082009 ») : on lit les 4 derniers
    chiffres, sinon « 20082009 » passerait devant « 2024 ».
    """
    years = {}
    for p in packages:
        suffix = p.get("name", "").removeprefix(prefix)
        if p.get("name", "").startswith(prefix) and suffix.isdigit():
            years[int(suffix[-4:])] = p
    if not years:
        raise ValueError(f"Aucun jeu « {prefix}<année> » trouvé sur opendata.swiss")
    return [years[y] for y in sorted(years, reverse=True)]


def latest_dataset(packages: list[dict[str, Any]], prefix: str) -> dict[str, Any]:
    """Jeu le plus récent : année la plus grande à la fin du nom du jeu."""
    return datasets_newest_first(packages, prefix)[0]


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

    def find_urls(self) -> list[tuple[str, str]]:
        """(nom du jeu, URL du fichier de données), du plus récent au plus ancien."""
        s = self.settings
        query = urllib.parse.urlencode(
            {"fq": f"organization:{s['organization']}", "q": s["dataset_prefix"], "rows": 100}
        )
        data = _get_json(f"{s['ckan_api']}?{query}", s["user_agent"], s["timeout_s"])
        out = []
        for package in datasets_newest_first(data["result"]["results"], s["dataset_prefix"]):
            try:
                out.append((package["name"], data_resource_url(package, s["resource_title_fr"])))
            except ValueError:
                continue
        return out

    def _download(self, url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": self.settings["user_agent"]})
        with urllib.request.urlopen(req, timeout=self.settings["timeout_s"]) as resp:
            data = resp.read()
        if data[:4] != b"PK\x03\x04":
            raise ValueError("Réponse inattendue de l'OFSP (pas un fichier XLSX)")
        return data

    def fetch(self, shared_dir: Path) -> Path:
        """Télécharge le jeu le plus récent qui publie les journées de soins.

        Un fichier déjà présent est gardé s'il les publie (sinon, ancien
        téléchargement de l'édition 2024 : on cherche une édition qui les publie).
        """
        dest = self.path(shared_dir)
        if dest.exists() and not self.settings["refresh"] and has_patient_days(dest):
            log.info("OFSP : fichier déjà présent (%s), pas de téléchargement", dest)
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        newest: bytes | None = None
        for name, url in self.find_urls():
            data = self._download(url)
            newest = newest or data
            dest.write_bytes(data)
            if has_patient_days(dest):
                log.info("OFSP : jeu le plus récent avec les journées de soins = %s", name)
                return dest
            log.info("OFSP : %s ne publie pas les journées de soins, édition précédente", name)
        if newest is None:
            raise ValueError("Aucun fichier de données OFSP trouvé sur opendata.swiss")
        log.warning("OFSP : aucune édition ne publie les journées de soins (patients non comptés)")
        dest.write_bytes(newest)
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


def _num(v: Any) -> float | None:
    """Nombre d'une cellule (« 870 », 870.0) ; vide ou texte = None."""
    if isinstance(v, int | float):
        return float(v)
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def _year(rows: list[dict[str, Any]]) -> int:
    return next((int(y) for r in rows if isinstance(y := r.get("JAHR"), int | float)), 0)


def _sheets(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    """(établissements de l'année la plus récente du fichier, sites, libellés des types)."""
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
            # l'édition 2023 a deux feuilles (2022 et 2023) : on garde la plus récente
            if _year(rows) >= _year(establishments):
                establishments = rows
        elif ws.title.lower().startswith("typolog"):
            for row in ws.iter_rows(values_only=True):
                if row and isinstance(row[0], str) and row[0].startswith("K") and len(row) > 2:
                    labels[row[0]] = _clean(row[2])  # colonne FR
    wb.close()
    if not establishments:
        raise ValueError(f"{path} : feuille des établissements introuvable")
    return establishments, sites, labels


def patient_days(e: dict[str, Any]) -> float | None:
    return next((d for c in PATIENT_DAYS_COLS if (d := _num(e.get(c))) is not None), None)


def has_patient_days(path: Path) -> bool:
    """Le fichier publie-t-il les journées de soins (au moins un établissement) ?"""
    try:
        establishments, _, _ = _sheets(path)
    except (ValueError, OSError, KeyError):
        return False
    return any(patient_days(e) is not None for e in establishments)


def mean_patients(e: dict[str, Any]) -> float | None:
    """Patients présents en moyenne = journées de soins ÷ jours de l'année.

    Même calcul que l'OFSP pour les lits (journées-lits ÷ 365, 366 les années
    bissextiles : description des chiffres-clés 2024, BettenStat). Journées sans
    jour de sortie ni traitements de longue durée (définition de l'OFSP).
    """
    days, year = patient_days(e), e.get("JAHR")
    if days is None or not isinstance(year, int | float):
        return None
    return days / (366 if calendar.isleap(int(year)) else 365)


def beds(e: dict[str, Any]) -> float | None:
    vals = [v for c in BEDS_COLS if (v := _num(e.get(c))) is not None]
    return sum(vals) if vals else None


def read_sites(path: Path) -> list[HospitalSite]:
    """Sites de la liste OFSP, avec le type OFS et les chiffres de leur établissement."""
    establishments, sites, labels = _sheets(path)

    def key(r: dict[str, Any]) -> tuple[str, str, str]:
        return _clean(r.get("Inst")), _clean(r.get("Adr")), _clean(r.get("Ort"))

    by_key = {key(e): e for e in establishments}
    out: list[HospitalSite] = []
    listed: set[tuple[str, str, str]] = set()

    def inpatient(s: dict[str, Any]) -> bool | None:
        la = _clean(s.get("LA_Standort"))
        return ("Stat" in la) if la else None

    n_inpatient: dict[tuple[str, str, str], int] = {}
    for s in sites:
        n_inpatient[key(s)] = n_inpatient.get(key(s), 0) + (inpatient(s) is True)

    def site(
        e: dict[str, Any],
        name: Any,
        adr: Any,
        ort: Any,
        canton: Any,
        hosp: bool | None,
        n_hosp: int,
    ) -> HospitalSite:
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
            beds=beds(e),
            patients=mean_patients(e),
            inpatient_sites=n_hosp,
            inpatient=hosp,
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
                inpatient(s),
                n_inpatient[key(s)],
            )
        )
    # Un établissement sans ligne de site : son adresse est celle de son unique site,
    # qui accueille donc tous ses patients
    for k, e in by_key.items():
        if k not in listed:
            out.append(site(e, e.get("Inst"), e.get("Adr"), e.get("Ort"), e.get("KT"), True, 1))
    return out
