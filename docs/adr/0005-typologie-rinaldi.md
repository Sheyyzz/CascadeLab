# 0005 · Typologie de Rinaldi : dépendances, pannes, états

**Statut** : acceptée · décembre 2026

**Contexte.** Rinaldi, Peerenboom et Kelly (2001) donnent le vocabulaire de
référence des interdépendances entre infrastructures. La première version du
modèle utilisait ses 4 types de dépendances, mais traitait la proximité
géographique comme une arête qui propage la panne. Or, d'après l'article, deux
sites proches ne se font pas tomber l'un l'autre : c'est un événement local qui
les touche en même temps.

**Décision.** Le modèle de `cascadelab/core/model.py` suit l'article sur quatre points :

| Notion de l'article | Dans le modèle |
|---|---|
| 4 types : physique, cyber, géographique, logique | `DependencyType` |
| Panne en cascade | arête avec `effect: panne`, `FailureMode.CASCADE` |
| Panne en escalade (une panne allonge la réparation d'une autre) | arête avec `effect: escalade`, `delay_min` = réparation allongée |
| Panne à cause commune (événement local) | `LocalEvent` dans le scénario, `FailureMode.CAUSE_COMMUNE` |
| Couplage serré ou lâche | `probability` et `delay_min` de l'arête |
| Dépendance (un sens) / interdépendance (deux sens) | arêtes orientées ; deux arêtes pour une interdépendance |
| États de fonctionnement (normal, crise, réparation) | `OperatingState`, champ `states` des arêtes et `state` du scénario |

Une arête `geographique` avec `effect: panne` est refusée à la création.

**Conséquences.**
- Les règles de `config/dependency_rules.yaml` ne créent plus de lien géographique.
- Un scénario contient des pannes initiales, des événements locaux, ou les deux.
- Étape 1 : seul l'état `normal` et l'effet `panne` sont simulés. L'escalade et
  les états `crise` / `reparation` arrivent à l'étape 2 avec la couche transports.
