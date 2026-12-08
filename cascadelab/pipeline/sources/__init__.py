"""Sources de données en plugins. Voir `base.py` pour le contrat."""

from cascadelab.pipeline.sources.base import REGISTRY, Source, register

__all__ = ["REGISTRY", "Source", "register"]
