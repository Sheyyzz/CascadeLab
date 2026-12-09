"""Assemble le graphe d'une ville à partir des sorties du pipeline.

data/processed/<ville>/<zone>/nodes.geojson         (cascadelab fetch)
data/processed/<ville>/<zone>/dependencies.geojson  (estimation des liens)
    ↓
data/processed/<ville>/<zone>/graph/nodes.parquet
data/processed/<ville>/<zone>/graph/dependencies.parquet
data/processed/<ville>/<zone>/graph/version.txt      (empreinte du contenu)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cascadelab.core.geo import resolve_zone
from cascadelab.core.model import Dependency, Node
from cascadelab.graph.files import (
    ParquetStore,
    data_version,
    read_dependencies_geojson,
    read_nodes_geojson,
)
from cascadelab.pipeline.run import city_slug, data_dir


@dataclass
class GraphBuild:
    nodes: list[Node]
    dependencies: list[Dependency]
    version: str
    directory: Path
    warnings: list[str] = field(default_factory=list)


def processed_dir(city: dict[str, Any], zone: str) -> Path:
    return data_dir() / "processed" / city_slug(city) / resolve_zone(city, zone).slug


def build_graph(city: dict[str, Any], zone: str = "demo") -> GraphBuild:
    base = processed_dir(city, zone)
    nodes_file = base / "nodes.geojson"
    if not nodes_file.exists():
        raise FileNotFoundError(nodes_file)
    nodes = read_nodes_geojson(nodes_file)
    warnings: list[str] = []
    deps_file = base / "dependencies.geojson"
    if deps_file.exists():
        deps = read_dependencies_geojson(deps_file)
    else:
        deps = []
        warnings.append(
            f"Pas de liens ({deps_file.name} absent) : lancer d'abord l'estimation des liens."
        )
    known = {n.id for n in nodes}
    unknown = [d for d in deps if d.source not in known or d.target not in known]
    if unknown:
        warnings.append(f"{len(unknown)} lien(s) vers des sites absents, ignorés.")
        deps = [d for d in deps if d not in unknown]

    store = ParquetStore(base / "graph")
    store.write(nodes, deps)
    version = data_version(nodes, deps)
    (store.directory / "version.txt").write_text(version + "\n", encoding="utf-8")
    return GraphBuild(nodes, deps, version, store.directory, warnings)


def load_graph(city: dict[str, Any], zone: str = "demo") -> GraphBuild:
    """Relit l'export Parquet ; le reconstruit s'il manque ou si les sources sont plus récentes."""
    base = processed_dir(city, zone)
    store = ParquetStore(base / "graph")
    sources = [p for p in (base / "nodes.geojson", base / "dependencies.geojson") if p.exists()]
    if store.exists() and all(
        p.stat().st_mtime <= store.nodes_path.stat().st_mtime for p in sources
    ):
        nodes, deps = store.nodes(), store.dependencies()
        return GraphBuild(nodes, deps, data_version(nodes, deps), store.directory)
    return build_graph(city, zone)
