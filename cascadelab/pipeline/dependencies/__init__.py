"""Estimation automatique des dépendances entre sites.

Les dépendances réelles ne sont pas publiques. Elles sont **estimées** à partir
des règles de `config/dependency_rules.yaml` (zones de desserte par proximité,
règles par type de site) et marquées `estimated=True`. Aucun lien n'est saisi à
la main : un nouveau site, ou une nouvelle ville, est relié automatiquement.

Un fichier de corrections optionnel (`cities/<ville>.overrides.yaml`) pourra
ajuster un lien précis, mais il n'est jamais nécessaire au fonctionnement.
"""

from cascadelab.pipeline.dependencies.rules import (
    EstimatedLink,
    RuleReport,
    apply_rule,
    estimate_dependencies,
)

__all__ = ["EstimatedLink", "RuleReport", "apply_rule", "estimate_dependencies"]
