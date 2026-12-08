# 0001 · Structure du dépôt

**Statut** : acceptée · décembre 2026

**Contexte.** Le projet suit le schéma d'architecture du plan, construit en 4
étapes à 5–8 h par semaine. Les modules Python (pipeline, graphe, moteur, IA,
bridge) s'échangent les mêmes objets.

**Décision.** Un seul dépôt et un seul paquet Python `cascadelab`, avec un
sous-module par bloc du schéma et un modèle de données commun dans
`cascadelab/core`. Les parties non Python (`map/`, `cyber-range/`) sont à la
racine. Une commande unique `cascadelab` pilote le tout.

**Conséquences.** Une seule installation (`uv sync`), des imports simples, une CI
unique. Les dépendances lourdes (torch, neo4j…) sont des extras installés à
l'étape qui en a besoin.
