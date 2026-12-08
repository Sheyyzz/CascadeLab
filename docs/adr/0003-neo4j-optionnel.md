# 0003 · Neo4j optionnel

**Statut** : acceptée · décembre 2026

**Contexte.** Neo4j est utile pour explorer le graphe et pour la démo, mais le
Monte-Carlo et le GNN travaillent sur des matrices, et la CI ne doit pas
dépendre d'une base lancée.

**Décision.** Le graphe est stocké derrière l'interface `graph.store.GraphStore`,
avec deux implémentations : export Parquet (`file`, par défaut) et `neo4j`.

**Conséquences.** Tests et simulations rapides sans Docker. Il faut garder les
deux implémentations cohérentes (tests communs).
