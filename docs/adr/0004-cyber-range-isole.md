# 0004 · Cyber range isolé à plusieurs cibles

**Statut** : acceptée · décembre 2026

**Contexte.** Règle du projet : le cyber reste dans le lab. On veut aussi
plusieurs points d'entrée à terme, pas seulement la station de pompage.

**Décision.** Le cyber range a son propre `docker-compose.yml` sur un réseau
`internal`. Chaque cible est un sous-dossier de `cyber-range/lab/` avec un
`target.yaml` qui la relie à des nœuds du graphe par sélecteur. Le bridge lit
les alertes depuis un volume en lecture seule.

**Conséquences.** Ajouter une cible ne touche ni au bridge ni au graphe. Le lab
ne peut joindre ni internet ni le réseau local.
