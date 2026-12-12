"""Chargement de la configuration : valeurs par défaut + ville + variables d'environnement.

Aucune ville n'est codée en dur : tout ce qui est propre à une ville est dans
`cities/<ville>.yaml`. Tester une autre ville = ajouter un fichier, rien d'autre.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CITIES_DIR = ROOT / "cities"
CONFIG_DIR = ROOT / "config"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def available_cities() -> list[str]:
    return sorted(p.stem for p in CITIES_DIR.glob("*.yaml"))


def load_city(name: str | None = None) -> dict[str, Any]:
    """Configuration complète d'une ville (défauts du projet + réglages de la ville)."""
    name = name or os.environ.get("CASCADELAB_CITY", "lausanne")
    path = CITIES_DIR / f"{name}.yaml"
    if not path.exists():
        raise FileNotFoundError(
            f"Ville inconnue : {name!r}. Villes disponibles : {', '.join(available_cities())}"
        )
    conf = _deep_merge(_read_yaml(CONFIG_DIR / "defaults.yaml"), _read_yaml(path))
    # dossier des données = nom du fichier (« geneve »), pas le nom affiché (« Genève ») :
    # la carte et la ligne de commande désignent la ville par ce nom sans accent
    conf.setdefault("slug", name)
    return conf


def load_dependency_rules() -> list[dict[str, Any]]:
    """Règles d'estimation des dépendances, communes à toutes les villes."""
    return _read_yaml(CONFIG_DIR / "dependency_rules.yaml").get("rules", [])


def load_impact_conf() -> dict[str, Any]:
    """Profils d'impact par type de site (Stergiopoulos 2016), communs à toutes les villes."""
    path = CONFIG_DIR / "impact.yaml"
    return _read_yaml(path) if path.exists() else {}


def load_repair_conf() -> dict[str, Any]:
    """Durées de panne publiées, par pays (config/reparation.yaml)."""
    path = CONFIG_DIR / "reparation.yaml"
    return _read_yaml(path) if path.exists() else {}
