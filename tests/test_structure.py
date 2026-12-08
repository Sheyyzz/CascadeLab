"""Vérifie les conventions de base de la structure."""

from pathlib import Path

import yaml
from typer.testing import CliRunner

from cascadelab.cli import app
from cascadelab.core import DependencyType
from cascadelab.core.config import ROOT, available_cities, load_city, load_dependency_rules


def test_quatre_types_de_dependances_rinaldi():
    assert {t.value for t in DependencyType} == {"physique", "cyber", "geographique", "logique"}


def test_lausanne_configuree():
    assert "lausanne" in available_cities()
    city = load_city("lausanne")
    assert city["name"] == "Lausanne"
    assert city["layers"]["energie"]["sources"] == ["osm"]  # hérité de config/defaults.yaml


def test_regles_de_dependances_valides():
    types = {t.value for t in DependencyType}
    rules = load_dependency_rules()
    assert rules
    for rule in rules:
        assert rule["type"] in types, rule["id"]
        assert 0 <= rule["probability"] <= 1, rule["id"]


def test_chaque_cible_du_lab_a_un_target_yaml():
    lab = ROOT / "cyber-range" / "lab"
    cibles = [d for d in lab.iterdir() if d.is_dir()]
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
