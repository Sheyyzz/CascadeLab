"""Vérification des « hôpitaux » OSM avec la liste officielle de l'OFSP.

Dans OSM, n'importe quel contributeur peut taguer un cabinet `amenity=hospital`
(ex. « Osteo 7/7 » à Lausanne). Les hôpitaux sont reliés aux postes > 36 kV, les
cliniques à tous les postes (`config/dependency_rules.yaml`) : un mauvais tag change
donc les liens. On s'appuie sur la liste de l'OFSP (« Chiffres-clés des hôpitaux
suisses », `sources/ofsp.py`) et sur la typologie des hôpitaux de l'OFS qu'elle
contient.

Règle (stricte, choisie le 9 déc. 2026) : un site OSM tagué hôpital **reste un
hôpital seulement s'il correspond à un site de la liste OFSP dont l'établissement
est de type K1xx** (hôpital de soins généraux). Sinon il devient une clinique :
- site absent de la liste ;
- établissement de type K2xx (clinique psychiatrique, de réadaptation, spécialisée).

Correspondance entre un site OSM et un site OFSP (aucun seuil de distance) :
1. **adresse identique** : rue, numéro et localité des tags `addr:*` d'OSM égaux à
   l'adresse du site OFSP (normalisation : `sources/adresses.normalize`) ;
2. **adresse dans le contour** : l'adresse OFSP, placée par le répertoire officiel
   des adresses de bâtiments (swisstopo, `sources/adresses.py`), tombe dans la
   surface OSM de l'hôpital (test du point dans le polygone, Shimrat 1962,
   `core/gpkg.point_in_polygon`, comme pour les postes OFEN).

Le résultat et sa raison sont écrits dans les attributs du nœud (`ofsp_*`), affichés
dans la fiche de la carte, avec les lits et les patients présents en moyenne du site
reconnu (`capacity_attrs`, règle dans `HospitalSite.patients_here`).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Protocol

from cascadelab.core.gpkg import point_in_polygon
from cascadelab.core.model import Node
from cascadelab.pipeline.sources.adresses import Address
from cascadelab.pipeline.sources.ofsp import HospitalSite, is_general_hospital
from cascadelab.pipeline.sources.osm import OUTLINE_KEY

HOSPITAL, CLINIC = "hospital", "clinic"


class Locator(Protocol):
    def locate(self, address: Address) -> tuple[float, float] | None: ...


@dataclass
class HospitalCheckReport:
    year: int | None = None
    confirmed: list[str] = field(default_factory=list)  # noms des hôpitaux confirmés
    reclassified: list[tuple[str, str]] = field(default_factory=list)  # (nom, raison)


def osm_address(node: Node) -> Address | None:
    a = node.attrs
    street = a.get("addr:street") or a.get("addr:place")
    number, npa, town = a.get("addr:housenumber"), a.get("addr:postcode"), a.get("addr:city")
    if not (street and number and town):
        return None
    return Address.parse(f"{street} {number}", f"{npa or '0000'} {town}")


def _matches(node: Node, site: HospitalSite, located: tuple[float, float] | None) -> str | None:
    """Comment le site OFSP a été reconnu dans le nœud OSM, ou None."""
    site_addr = Address.parse(site.address, site.locality)
    node_addr = osm_address(node)
    if site_addr and node_addr and node_addr.same_building(site_addr):
        return "adresse identique"
    shape = node.attrs.get(OUTLINE_KEY)
    if located and shape and any(point_in_polygon(*located, poly) for poly in shape):
        return "adresse dans le contour OSM"
    return None


def capacity_attrs(site: HospitalSite) -> dict[str, object]:
    """Lits et patients présents (OFSP) pour la fiche et le moteur, si publiés.

    `ofsp_patients_exact` : False = « au plus » (chiffre de l'établissement entier,
    hospitalisant sur plusieurs sites). `ofsp_cle` : un même site OFSP n'est compté
    qu'une fois, même s'il est reconnu dans plusieurs bâtiments OSM.
    """
    here = site.patients_here()
    if here is None:
        return {}
    patients, exact = here
    # site publié sans hospitalisation : ni patients ni lits d'hospitalisation
    lits = 0.0 if site.inpatient is False else site.beds
    return {
        "ofsp_annee": site.year,
        "ofsp_lits": round(lits, 1) if lits is not None else None,
        "ofsp_patients": round(patients, 1),
        "ofsp_patients_exact": exact,
        "ofsp_sites_hosp": site.inpatient_sites,
        # exact : le site ; au plus : l'établissement (son total ne compte qu'une fois)
        "ofsp_cle": f"{site.establishment} · {site.name}" if exact else site.establishment,
    }


def verify_hospitals(
    nodes: Iterable[Node],
    sites: list[HospitalSite],
    locator: Locator,
    report: HospitalCheckReport | None = None,
) -> list[Node]:
    report = report if report is not None else HospitalCheckReport()
    report.year = next((s.year for s in sites if s.year), None)
    year = f" {report.year}" if report.year else ""
    nodes = list(nodes)
    candidates = [n for n in nodes if n.kind == HOSPITAL and n.source == "osm"]
    ids = {n.id for n in candidates}
    located: dict[int, tuple[float, float] | None] = {}
    if any(OUTLINE_KEY in n.attrs for n in candidates):
        for i, s in enumerate(sites):
            addr = Address.parse(s.address, s.locality)
            located[i] = locator.locate(addr) if addr else None

    out = []
    for n in nodes:
        if n.id not in ids:
            out.append(n)
            continue
        found = [
            (s, how)
            for i, s in enumerate(sites)
            if (how := _matches(n, s, located.get(i))) is not None
        ]
        general = [(s, how) for s, how in found if is_general_hospital(s.type_code)]
        attrs = {**n.attrs, "osm_kind": HOSPITAL}
        if general:
            s, how = general[0]
            attrs.update(
                ofsp_statut="confirme",
                ofsp_raison=f"Hôpital de la liste OFSP{year} ({how})",
                ofsp_etablissement=s.establishment,
                ofsp_type=f"{s.type_code} · {s.type_label}".strip(" ·"),
                **capacity_attrs(s),
            )
            report.confirmed.append(n.name or n.id)
            out.append(replace(n, attrs=attrs))
            continue
        if found:
            s, how = found[0]
            reason = f"Clinique spécialisée selon la typologie OFS ({s.type_code}, {how})"
            attrs.update(
                ofsp_etablissement=s.establishment,
                ofsp_type=f"{s.type_code} · {s.type_label}".strip(" ·"),
                **capacity_attrs(s),
            )
        else:
            reason = f"Absent de la liste OFSP{year}"
        attrs.update(ofsp_statut="reclasse", ofsp_raison=reason)
        report.reclassified.append((n.name or n.id, reason))
        out.append(replace(n, kind=CLINIC, attrs=attrs))
    return out


def strip_outlines(nodes: Iterable[Node]) -> list[Node]:
    """Retire les contours (attribut interne, trop lourd pour nodes.geojson)."""
    return [
        replace(n, attrs={k: v for k, v in n.attrs.items() if k != OUTLINE_KEY})
        if OUTLINE_KEY in n.attrs
        else n
        for n in nodes
    ]
