"""Vérifie les conventions de base de la structure."""

from pathlib import Path

import yaml
from typer.testing import CliRunner

from cascadelab.cli import app
from cascadelab.core import DependencyEffect, DependencyType, OperatingState
from cascadelab.core.config import ROOT, available_cities, load_city, load_dependency_rules


def test_quatre_types_de_dependances_rinaldi():
    assert {t.value for t in DependencyType} == {"physique", "cyber", "geographique", "logique"}


def test_lausanne_configuree():
    assert "lausanne" in available_cities()
    city = load_city("lausanne")
    assert city["name"] == "Lausanne"
    assert city["layers"]["energie"]["sources"] == ["ofen", "osm"]  # hérité de config/defaults.yaml


def test_regles_de_dependances_valides():
    types = {t.value for t in DependencyType}
    effects = {e.value for e in DependencyEffect}
    states = {s.value for s in OperatingState}
    rules = load_dependency_rules()
    assert rules
    for rule in rules:
        assert rule["type"] in types, rule["id"]
        assert rule["effect"] in effects, rule["id"]
        assert set(rule["states"]) <= states, rule["id"]
        assert 0 <= rule["probability"] <= 1, rule["id"]


def test_aucune_regle_ne_propage_par_proximite():
    """Rinaldi (2001) : la proximité est une cause commune, pas une cascade."""
    for rule in load_dependency_rules():
        assert rule["type"] != DependencyType.GEOGRAPHIQUE, rule["id"]


def test_scenarios_exemples_lisibles():
    for path in (ROOT / "scenarios").glob("*.yaml"):
        sc = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert sc.get("failures") or sc.get("events"), path.name


def test_chaque_cible_du_lab_a_un_target_yaml():
    lab = ROOT / "cyber-range" / "lab"
    cibles = [d for d in lab.iterdir() if d.is_dir() and d.name != "_commun"]
    assert len(cibles) >= 2
    for d in cibles:
        target = yaml.safe_load((d / "target.yaml").read_text(encoding="utf-8"))
        assert "graph_nodes" in target, d.name


def test_cli_liste_les_villes():
    result = CliRunner().invoke(app, ["villes"])
    assert result.exit_code == 0
    assert "lausanne" in result.stdout


def test_pas_de_donnees_brutes_dans_git():
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for d in ("data/raw/", "data/processed/", "data/runs/"):
        assert d in gitignore
    assert Path(ROOT / "data" / "demo").is_dir()
