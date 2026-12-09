"""Lecture et écriture du graphe sur disque, sans base de données.

- `read_nodes_geojson` / `read_dependencies_geojson` : sorties du pipeline
  (`cascadelab fetch` pour les sites, estimation des liens pour les dépendances).
- `ParquetStore` : export Parquet du graphe (`nodes.parquet`, `dependencies.parquet`),
  utilisé par le moteur, les tests et plus tard l'entraînement du GNN.
- `data_version` : empreinte du contenu du graphe, enregistrée avec chaque run.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from cascadelab.core.model import (
    Dependency,
    DependencyEffect,
    DependencyType,
    Layer,
    Node,
    OperatingState,
)

_NODE_KEYS = {"id", "layer", "kind", "name", "source"}


def _dep_field_names() -> set[str]:
    return {f.name for f in dataclasses.fields(Dependency)}


def node_to_record(n: Node) -> dict[str, Any]:
    return {
        "id": n.id,
        "layer": n.layer.value,
        "kind": n.kind,
        "lon": n.lon,
        "lat": n.lat,
        "name": n.name,
        "source": n.source,
        "attrs": json.dumps(n.attrs, ensure_ascii=False, sort_keys=True, default=str),
    }


def node_from_record(r: dict[str, Any]) -> Node:
    attrs = r.get("attrs") or {}
    if isinstance(attrs, str):
        attrs = json.loads(attrs)
    return Node(
        id=str(r["id"]),
        layer=Layer(r["layer"]),
        kind=str(r["kind"]),
        lon=float(r["lon"]),
        lat=float(r["lat"]),
        name=r.get("name"),
        source=r.get("source"),
        attrs=attrs,
    )


def dependency_to_record(d: Dependency) -> dict[str, Any]:
    rec: dict[str, Any] = {}
    for f in dataclasses.fields(d):
        v = getattr(d, f.name)
        if f.name == "states":
            v = [s.value for s in v]
        elif hasattr(v, "value"):
            v = v.value
        rec[f.name] = v
    return rec


def dependency_from_record(r: dict[str, Any]) -> Dependency:
    """Crée une `Dependency` en ignorant les champs que cette version ne connaît pas."""
    known = _dep_field_names()
    kw = {k: v for k, v in r.items() if k in known and v is not None}
    kw["type"] = DependencyType(kw["type"])
    if "effect" in kw:
        kw["effect"] = DependencyEffect(kw["effect"])
    if "states" in kw:
        states = kw["states"]
        if isinstance(states, str):
            states = [states]
        kw["states"] = tuple(OperatingState(s) for s in states)
    for key in ("probability", "delay_min", "confidence"):
        if key in kw:
            kw[key] = float(kw[key])
    if "min_sources" in kw:
        kw["min_sources"] = int(kw["min_sources"])
    return Dependency(**kw)


def read_nodes_geojson(path: Path) -> list[Node]:
    data = json.loads(path.read_text(encoding="utf-8"))
    nodes = []
    for feat in data.get("features", []):
        props = dict(feat.get("properties") or {})
        lon, lat = feat["geometry"]["coordinates"][:2]
        attrs = {k: v for k, v in props.items() if k not in _NODE_KEYS}
        nodes.append(
            node_from_record(
                {
                    "id": props.get("id", feat.get("id")),
                    "layer": props["layer"],
                    "kind": props["kind"],
                    "lon": lon,
                    "lat": lat,
                    "name": props.get("name"),
                    "source": props.get("source"),
                    "attrs": attrs,
                }
            )
        )
    return nodes


def read_dependencies_geojson(path: Path) -> list[Dependency]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [dependency_from_record(f.get("properties") or {}) for f in data.get("features", [])]


def data_version(nodes: Iterable[Node], deps: Iterable[Dependency]) -> str:
    """Empreinte SHA-256 (12 caractères) du contenu du graphe, indépendante de l'ordre."""
    payload = {
        "nodes": sorted((node_to_record(n) for n in nodes), key=lambda r: r["id"]),
        "deps": sorted(
            (dependency_to_record(d) for d in deps),
            key=lambda r: json.dumps(r, sort_keys=True, default=str),
        ),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


class ParquetStore:
    """Graphe exporté en deux fichiers Parquet dans un dossier."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)

    @property
    def nodes_path(self) -> Path:
        return self.directory / "nodes.parquet"

    @property
    def deps_path(self) -> Path:
        return self.directory / "dependencies.parquet"

    def exists(self) -> bool:
        return self.nodes_path.exists() and self.deps_path.exists()

    def write(self, nodes: Iterable[Node], deps: Iterable[Dependency]) -> None:
        import pyarrow as pa
        import pyarrow.parquet as pq

        nodes, deps = list(nodes), list(deps)
        self.directory.mkdir(parents=True, exist_ok=True)
        node_schema = pa.schema(
            [
                ("id", pa.string()),
                ("layer", pa.string()),
                ("kind", pa.string()),
                ("lon", pa.float64()),
                ("lat", pa.float64()),
                ("name", pa.string()),
                ("source", pa.string()),
                ("attrs", pa.string()),
            ]
        )
        pq.write_table(
            pa.Table.from_pylist([node_to_record(n) for n in nodes], schema=node_schema),
            self.nodes_path,
        )
        dep_records = [dependency_to_record(d) for d in deps]
        if dep_records:
            dep_table = pa.Table.from_pylist(dep_records)
        else:  # table vide mais avec les colonnes
            names = [f.name for f in dataclasses.fields(Dependency)]
            dep_table = pa.table({name: pa.array([], pa.string()) for name in names})
        pq.write_table(dep_table, self.deps_path)

    def nodes(self) -> list[Node]:
        import pyarrow.parquet as pq

        return [node_from_record(r) for r in pq.read_table(self.nodes_path).to_pylist()]

    def dependencies(self) -> list[Dependency]:
        import pyarrow.parquet as pq

        return [dependency_from_record(r) for r in pq.read_table(self.deps_path).to_pylist()]
