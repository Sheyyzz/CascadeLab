"""Nettoyage des nœuds produits par les sources. Voir `conflate.py`, `dedup.py`
et `verif_hopitaux.py`."""

from cascadelab.pipeline.clean.conflate import ConflateReport, conflate
from cascadelab.pipeline.clean.dedup import deduplicate
from cascadelab.pipeline.clean.verif_hopitaux import (
    HospitalCheckReport,
    strip_outlines,
    verify_hospitals,
)

__all__ = [
    "ConflateReport",
    "HospitalCheckReport",
    "conflate",
    "deduplicate",
    "strip_outlines",
    "verify_hospitals",
]
