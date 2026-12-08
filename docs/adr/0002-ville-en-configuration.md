# 0002 · Ville en configuration, liens estimés par règles

**Statut** : acceptée · décembre 2026

**Contexte.** On veut pouvoir tester une autre ville (Genève par exemple) sans
manipulation manuelle. Les dépendances réelles entre sites ne sont pas publiques.

**Décision.** Tout ce qui est propre à une ville est dans `cities/<ville>.yaml`.
Les dépendances sont estimées par des règles communes
(`config/dependency_rules.yaml` : proximité, type de site, type Rinaldi,
probabilité, délai) et marquées `estimated`. Les scénarios et les cibles du
cyber range désignent les nœuds par sélecteur, jamais par identifiant.

**Conséquences.** Une nouvelle ville suisse ne demande qu'un fichier, car les
sources du plan sont nationales. Les règles devront être calibrées et leurs
limites expliquées dans le rapport.
