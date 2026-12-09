# Données

| Dossier | Contenu | Dans git ? |
|---|---|---|
| `raw/` | Téléchargements bruts, par ville | non |
| `raw/_commun/` | Jeux nationaux communs à toutes les villes (ex. OFEN > 36 kV) | non |
| `processed/` | Nœuds et arêtes nettoyés, export Parquet du graphe | non |
| `runs/` | Résultats de simulation rejouables (scénario, version des données, graine) | non |
| `demo/` | Données **floutées ou synthétiques** pour la démo publique | oui |

Tout ce qui n'est pas dans `demo/` se régénère avec `cascadelab build --city <ville>`.
Règle du projet : pas de carte des points faibles en public, donc rien de précis
ne sort de `raw/` ou `processed/`.
