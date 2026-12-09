"""Sources de données en plugins. Voir `base.py` pour le contrat."""

from cascadelab.pipeline.sources import gtfs, ofcom, ofen, ofs, osm  # noqa: F401  (enregistre les sources)
from cascadelab.pipeline.sources.base import REGISTRY, Source, SourceRequest, register

__all__ = ["REGISTRY", "Source", "SourceRequest", "register"]
