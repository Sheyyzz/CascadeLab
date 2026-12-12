"""Vérification des hôpitaux OSM avec la liste OFSP, testée hors ligne.

Le fichier XLSX de test est construit à la volée : mêmes feuilles et colonnes que
« Chiffres-clés des hôpitaux suisses » (établissements, sites, typologie).
"""

from pathlib import Path

import openpyxl
import pytest

from cascadelab.core.geo import Zone
from cascadelab.core.model import Layer, Node
from cascadelab.pipeline.clean import HospitalCheckReport, strip_outlines, verify_hospitals
from cascadelab.pipeline.sources.adresses import Address, normalize, parse_label, same_text
from cascadelab.pipeline.sources.ofsp import (
    data_resource_url,
    is_general_hospital,
    latest_dataset,
    read_sites,
)
from cascadelab.pipeline.sources.osm import OUTLINE_KEY, build_query, outlines, parse_elements


def _xlsx(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "KZ2099_KZP99"
    # lits par type d'activité et journées de soins (noms de l'édition 2023) ; 2099 n'est
    # pas bissextile : 365 jours
    ws.append(["JAHR", "KT", "Inst", "Adr", "Ort", "Typ", "PtageStatMST", "BettenStatA",
               "BettenStatP"])  # fmt: skip
    ws.append([2099, "VD", "Hôpital Central", "Rue du Centre 21", "1011 Ville", "K111",
               365_000, 900, 300])  # fmt: skip
    ws.append([2099, "VD", "Clinique des Yeux", "Avenue de France 15", "1004 Ville", "K235",
               3650, "12", ""])  # fmt: skip
    ws.append([2099, "VD", "Petit Hôpital", "#N/A", "1000 Ville", "K123", None, 20, None])
    ws = wb.create_sheet("Standorte_KZ2099_KZP99")
    ws.append(["JAHR", "KT", "Inst", "Adr", "Ort", "AnzStand", "KT_Standort", "Standort",
               "Adr_Standort", "Ort_Standort", "LA_Standort"])  # fmt: skip
    ws.append([2099, "VD", "Hôpital Central", "Rue du Centre 21", "1011 Ville", 2, "VD",
               "H?pital Central", "Rue du Centre 21", "1011 Ville", "Amb, Stat"])  # fmt: skip
    ws.append([2099, "VD", "Hôpital Central", "Rue du Centre 21", "1011 Ville", 2, "VD",
               "Psychiatrie", "Chemin du Lac 3", "1200 Autre", "Amb, Stat"])  # fmt: skip
    ws.append([2099, "VD", "Hôpital Central", "Rue du Centre 21", "1011 Ville", 2, "VD",
               "Permanence", "Place de la Gare 1", "1011 Ville", "Amb"])  # fmt: skip
    ws.append([2099, "VD", "Clinique des Yeux", "Avenue de France 15", "1004 Ville", 1, "VD",
               "Clinique des Yeux", "Avenue de France 15", "1004 Ville", "Amb, Stat"])  # fmt: skip
    ws = wb.create_sheet("Typologie")
    ws.append(["Code", "DE", "FR", "IT"])
    ws.append(["K111", "Universitätsspital", "Hôpital universitaire", "Ospedale"])
    ws.append(["K235", "Spezialklinik", "Clinique spécialisée : Divers", "Clinica"])
    out = path / "kz.xlsx"
    wb.save(out)
    return out


@pytest.fixture
def sites(tmp_path):
    return read_sites(_xlsx(tmp_path))


def test_lecture_des_sites(sites):
    by_name = {s.name: s for s in sites}
    assert len(sites) == 5  # 4 sites + 1 établissement sans ligne de site
    central = by_name["H?pital Central"]
    assert (central.type_code, central.type_label, central.year) == (
        "K111",
        "Hôpital universitaire",
        2099,
    )
    assert by_name["Psychiatrie"].type_code == "K111"  # type de l'établissement
    assert by_name["Petit Hôpital"].address == ""  # « #N/A » = vide


def test_lits_et_patients(sites):
    by_name = {s.name: s for s in sites}
    central = by_name["H?pital Central"]
    assert central.beds == 1200 and central.patients == 1000  # 365 000 journées ÷ 365
    # deux sites d'hospitalisation : au plus le total de l'établissement
    assert central.inpatient_sites == 2 and central.patients_here() == (1000, False)
    assert by_name["Psychiatrie"].patients_here() == (1000, False)
    assert by_name["Permanence"].patients_here() == (0, True)  # ambulatoire seulement
    yeux = by_name["Clinique des Yeux"]
    assert yeux.beds == 12 and yeux.patients_here() == (10, True)  # seul site
    petit = by_name["Petit Hôpital"]
    assert petit.beds == 20 and petit.patients_here() is None  # journées non publiées


def test_journees_annee_bissextile():
    from cascadelab.pipeline.sources.ofsp import mean_patients

    assert mean_patients({"JAHR": 2024, "PflegetageT": "366"}) == 1
    assert mean_patients({"JAHR": 2023, "PtageStatMST": 365}) == 1
    assert mean_patients({"JAHR": 2024, "PflegetageT": None}) is None


def test_edition_sans_journees(tmp_path):
    from cascadelab.pipeline.sources.ofsp import has_patient_days

    assert has_patient_days(_xlsx(tmp_path))
    wb = openpyxl.Workbook()
    wb.active.title = "KZ2024_KZP24"
    wb.active.append(["JAHR", "KT", "Inst", "Adr", "Ort", "Typ", "PflegetageT"])
    wb.active.append([2024, "VD", "A", "Rue 1", "1000 Ville", "K111", None])
    wb.save(tmp_path / "kz24.xlsx")
    assert not has_patient_days(tmp_path / "kz24.xlsx")


def test_typologie_ofs():
    assert is_general_hospital("K111") and is_general_hospital("K123")
    assert not is_general_hospital("K211") and not is_general_hospital("K235")


def test_jeu_le_plus_recent():
    prefix = "kennzahlen-der-schweizer-spitaler-"
    packages = [
        {"name": prefix + "2023"},
        {"name": prefix + "20082009"},  # jeu sur deux années : lu 2009, pas 20 082 009
        {"name": prefix + "2024", "resources": [
            {"format": "PDF", "title": {"fr": "Publication"}, "url": "a.pdf"},
            {"format": "XLS", "title": {"fr": "Données « Chiffres-clés 2024 »"}, "url": "d.xlsx"},
            {"format": "XLS", "title": {"fr": "Série temporelle"}, "url": "t.xlsx"},
        ]},
        {"name": "qualitatsindikatoren-2025"},
    ]  # fmt: skip
    latest = latest_dataset(packages, prefix)
    assert latest["name"].endswith("2024")
    assert data_resource_url(latest, "Données") == "d.xlsx"


def test_normalisation_des_adresses():
    assert normalize("Rue de l’Hôpital  3") == "rue de l'hopital 3"
    assert same_text("H?pital", "Hôpital")  # lettre perdue dans le fichier OFSP
    assert same_text("Vieux-Séquoia", "vieux sequoia")
    assert not same_text("Avenue Vinet", "Avenue Alexandre-Vinet")


def test_adresse_et_libelle_swisstopo():
    a = Address.parse("Rue du Bugnon 21", "1011 Lausanne")
    found = parse_label("Rue du Bugnon 21 <b>1005 Lausanne</b>")
    assert a is not None and found is not None
    assert found.same_building(a)  # NPA propre à l'institution : non comparé
    assert not parse_label("Rue du Bugnon 25 <b>1011 Lausanne</b>").same_building(a)
    assert Address.parse("Route de Valmont", "1823 Glion") is None  # pas de numéro


SQUARE = [[[(6.0, 46.0), (6.01, 46.0), (6.01, 46.01), (6.0, 46.01), (6.0, 46.0)]]]


def _hospital(id_, name, attrs=None):
    return Node(id_, Layer.SANTE_SECOURS, "hospital", 6.005, 46.005, name, "osm", attrs or {})


class FakeLocator:
    def __init__(self, points):
        self.points = points

    def locate(self, address):
        return self.points.get(f"{address.street} {address.number}")


def test_verification_des_hopitaux(sites):
    addr = {"addr:street": "Rue du Centre", "addr:housenumber": "21", "addr:city": "Ville"}
    nodes = [
        _hospital("osm:way/1", "Hôpital (adresse)", addr),
        _hospital("osm:way/2", "Campus", {OUTLINE_KEY: SQUARE}),
        _hospital(
            "osm:node/3",
            "Yeux",
            {"addr:street": "Avenue de France", "addr:housenumber": "15", "addr:city": "Ville"},
        ),  # fmt: skip
        _hospital("osm:node/4", "Osteo 7/7"),
        Node("osm:node/5", Layer.SANTE_SECOURS, "clinic", 6.0, 46.0, "Cabinet", "osm"),
    ]
    locator = FakeLocator({"Rue du Centre 21": (6.005, 46.005)})  # dans le carré
    report = HospitalCheckReport()
    out = {n.id: n for n in verify_hospitals(nodes, sites, locator, report)}

    assert out["osm:way/1"].kind == "hospital"
    assert "adresse identique" in out["osm:way/1"].attrs["ofsp_raison"]
    assert out["osm:way/2"].kind == "hospital"
    assert "contour" in out["osm:way/2"].attrs["ofsp_raison"]
    assert out["osm:way/2"].attrs["ofsp_type"].startswith("K111")
    central = out["osm:way/1"].attrs
    assert (central["ofsp_patients"], central["ofsp_patients_exact"]) == (1000, False)
    assert central["ofsp_lits"] == 1200 and central["ofsp_cle"] == "Hôpital Central"

    yeux = out["osm:node/3"]
    assert yeux.kind == "clinic" and yeux.attrs["ofsp_statut"] == "reclasse"
    assert "K235" in yeux.attrs["ofsp_raison"] and yeux.attrs["osm_kind"] == "hospital"
    assert (yeux.attrs["ofsp_patients"], yeux.attrs["ofsp_patients_exact"]) == (10, True)

    osteo = out["osm:node/4"]
    assert osteo.kind == "clinic"
    assert osteo.attrs["ofsp_raison"].startswith("Absent de la liste OFSP 2099")
    assert "ofsp_patients" not in osteo.attrs

    assert out["osm:node/5"] == nodes[4]  # les cliniques ne sont pas touchées
    assert report.year == 2099 and len(report.confirmed) == 2 and len(report.reclassified) == 2
    assert all(OUTLINE_KEY not in n.attrs for n in strip_outlines(out.values()))


def test_requete_overpass_avec_contours():
    q = build_query(
        {"hospital": ["amenity=hospital"], "clinic": ["amenity=clinic"]},
        Zone("z", lat=46.5, lon=6.6, radius_m=100),
        outline_kinds=["hospital"],
    )
    assert ".sites out center tags;" in q
    assert 'way.sites["amenity"="hospital"];' in q and "out geom;" in q
    assert 'way.sites["amenity"="clinic"]' not in q


def test_contours_osm():
    ring = [{"lon": x, "lat": y} for x, y in SQUARE[0][0]]
    half1, half2 = ring[:3], ring[2:]
    data = {
        "elements": [
            {"type": "way", "id": 1, "center": {"lon": 6.005, "lat": 46.005},
             "tags": {"amenity": "hospital", "name": "A"}},
            {"type": "relation", "id": 2, "center": {"lon": 6.005, "lat": 46.005},
             "tags": {"amenity": "hospital", "name": "B"}},
            {"type": "way", "id": 1, "geometry": ring, "tags": {"amenity": "hospital"}},
            {"type": "relation", "id": 2, "tags": {"amenity": "hospital"}, "members": [
                {"type": "way", "role": "outer", "geometry": half1},
                {"type": "way", "role": "outer", "geometry": half2[::-1]},
            ]},
        ]
    }  # fmt: skip
    assert set(outlines(data)) == {"way/1", "relation/2"}
    nodes = list(parse_elements(data, Layer.SANTE_SECOURS, {"hospital": ["amenity=hospital"]}))
    assert [n.name for n in nodes] == ["A", "B"]  # sortie `out geom` non dupliquée
    assert all(OUTLINE_KEY in n.attrs for n in nodes)


def test_telechargement_edition_avec_journees(tmp_path, monkeypatch):
    """L'édition la plus récente sans journées (2024) est sautée pour la précédente."""
    from cascadelab.pipeline.sources.ofsp import OfspHospitals

    sans = tmp_path / "sans"
    sans.mkdir()
    wb = openpyxl.Workbook()
    wb.active.title = "KZ2024_KZP24"
    wb.active.append(["JAHR", "KT", "Inst", "Adr", "Ort", "Typ", "PflegetageT"])
    wb.active.append([2024, "VD", "A", "Rue 1", "1000 Ville", "K111", None])
    wb.save(sans / "kz.xlsx")
    fichiers = {"u2024": (sans / "kz.xlsx").read_bytes(), "u2099": _xlsx(tmp_path).read_bytes()}
    ofsp = OfspHospitals()
    monkeypatch.setattr(ofsp, "find_urls", lambda: [("j-2024", "u2024"), ("j-2099", "u2099")])
    monkeypatch.setattr(ofsp, "_download", lambda url: fichiers[url])
    shared = tmp_path / "commun"
    ofsp.fetch(shared)
    assert ofsp.load(shared)[0].year == 2099
    # un ancien téléchargement sans journées est remplacé au prochain fetch
    ofsp.path(shared).write_bytes(fichiers["u2024"])
    ofsp.fetch(shared)
    assert ofsp.load(shared)[0].year == 2099
