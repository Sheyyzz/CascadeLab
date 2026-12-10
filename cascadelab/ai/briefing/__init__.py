"""IA 2 · LLM de briefing : transforme la dernière cascade en note de crise (étape 3).

- `faits.py`     : fiche de faits calculée sans IA (rubriques ETHANE, doctrine JESIP).
- `redaction.py` : résumé par un LLM local (Ollama), chiffres vérifiés contre les faits
                   (precision-source, Nan et al. 2021), sinon résumé sans IA.

Sortie : data/processed/<ville>/<zone>/briefing.json, lu par la carte (zone Briefing).
Détails et sources : docs/briefing.md.
"""

from cascadelab.ai.briefing.redaction import appel_ollama, ecrire, rediger

__all__ = ["appel_ollama", "ecrire", "rediger"]
