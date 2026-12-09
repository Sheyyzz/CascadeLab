"""Nettoyage des nœuds produits par les sources. Voir `conflate.py` et `dedup.py`."""

from cascadelab.pipeline.clean.conflate import ConflateReport, conflate
from cascadelab.pipeline.clean.dedup import deduplicate

__all__ = ["ConflateReport", "conflate", "deduplicate"]
