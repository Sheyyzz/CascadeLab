"""Cibles du lab : lecture des `cyber-range/lab/*/target.yaml`."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from cascadelab.core.config import ROOT

LAB = ROOT / "cyber-range" / "lab"
SEVERITES = ("low", "medium", "high")  # ordre croissant


@dataclass(frozen=True)
class Cible:
    id: str
    nom: str  # nom lisible, affiché sur la carte
    description: str
    protocol: str
    hosts: dict[str, str]  # nom de machine → adresse IP
    graph_nodes: list[dict[str, Any]]
    sources: tuple[str, ...]
    min_severity: str


def charger_cibles(lab: Path = LAB) -> list[Cible]:
    cibles = []
    for f in sorted(lab.glob("*/target.yaml")):
        if f.parent.name.startswith("_"):
            continue
        t = yaml.safe_load(f.read_text(encoding="utf-8"))
        det = t.get("detection") or {}
        sev = det.get("min_severity", "high")
        if sev not in SEVERITES:
            raise ValueError(f"{f} : min_severity {sev!r} (attendu : {', '.join(SEVERITES)})")
        cibles.append(
            Cible(
                id=t["id"],
                nom=str(t.get("nom") or t["id"]),
                description=str(t.get("description", "")).strip(),
                protocol=t.get("protocol", ""),
                hosts={str(k): str(v) for k, v in (t.get("hosts") or {}).items()},
                graph_nodes=list(t.get("graph_nodes") or []),
                sources=tuple(det.get("sources") or ()),
                min_severity=sev,
            )
        )
    return cibles


def cible_de(hote_ou_ip: str, cibles: list[Cible]) -> Cible | None:
    """La cible qui contient une machine (par nom ou par adresse)."""
    for c in cibles:
        if hote_ou_ip in c.hosts or hote_ou_ip in c.hosts.values():
            return c
    return None
