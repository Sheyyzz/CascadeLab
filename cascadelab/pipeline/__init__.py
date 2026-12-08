"""Pipeline de données : sources ouvertes → nettoyage → dépendances estimées.

Étapes, dans l'ordre :
1. `sources/`      télécharger chaque couche (un plugin par source)
2. `clean/`        nettoyer et convertir en `core.Node`
3. `dependencies/` estimer les liens entre sites avec les règles de `config/`
"""
