# Moteur de cascade (étape 1)

```
cascadelab build --city lausanne                               sites + liens → graphe Parquet
cascadelab simulate scenarios/exemple-panne-poste.yaml         Monte-Carlo + risque
```

Le moteur prend un scénario (`scenarios/*.yaml`) et rend un `Impact`
(`cascadelab/core/model.py`), comme le fera le GNN à l'étape 3. Chaque run est
enregistré dans `data/runs/<run>/` avec le scénario, la graine et la version
des données : relancer `scenario.yaml` de ce dossier redonne le même résultat.

## 1. Probabilité de panne : Monte-Carlo

Code : [`cascadelab/engine/monte_carlo.py`](../cascadelab/engine/monte_carlo.py).

Dans chaque tirage :

- chaque lien « panne » u → v transmet la panne avec sa probabilité p_uv
  (tirage de Bernoulli, une fois par tirage) ;
- le site v tombe à l'instant **t_v = min (t_u + d_uv)** sur ses liens actifs,
  d_uv étant le délai du lien : c'est le plus court chemin en temps sur les
  liens tirés (modèle en cascade indépendante, avec délais) ;
- pour un groupe redondant de n liens (`group`, `min_sources`, d'après
  Mühlhofer et al. 2023), v tombe quand il lui reste moins de `min_sources`
  sources : t_v est le **k-ième plus petit** temps d'arrivée, k = n − min_sources + 1 ;
- un site est en panne si t_v ≤ horizon.

Sur N tirages : **P̂(v) = k_v / N**, avec l'intervalle de confiance à 95 % de
Wilson, et le délai médian avant panne. Le test
`test_monte_carlo_retombe_sur_la_formule_exacte` vérifie que, sur deux chemins
indépendants, le résultat retombe sur P(v) = 1 − ∏_chemins (1 − ∏_liens p).

Les événements locaux (`LocalEvent`) touchent tous les sites du rayon en même
temps : panne à cause commune (Rinaldi 2001), puis cascade normale.

## 2. Risque des chemins : Stergiopoulos et al. (2016)

Code : [`cascadelab/engine/risk.py`](../cascadelab/engine/risk.py) ·
article : https://doi.org/10.1016/j.ijcip.2015.12.002

Pour un chemin de cascade Y0 → Y1 → … → Yn :

| | Formule |
|---|---|
| Probabilité du chemin | L_{Y0..Yn} = ∏_{i=0}^{n−1} L_{Yi,Yi+1} |
| Risque d'ordre n (éq. 1) | R_{Y0..Yn} = L_{Y0..Yn} · I_{Yn−1,Yn} |
| Risque cumulé (éq. 2) | DR_{Y0..Yn} = Σ_{i=1}^{n} R_{Y0..Yi} |
| Impact lent | I(t) = I^(t/T) |
| Impact linéaire | I(t) = I · t / T |
| Impact rapide | I(t) = I · log_T(t) |
| Après T | I(t) = I |

I va de 1 à 9 ; t et T sont sur l'échelle de temps de l'article
(1 = 15 min, 2 = 1 h, 3 = 3 h, 4 = 12 h, 5 = 24 h, 6 = 48 h, 7 = 1 semaine,
8 = 2 semaines, 9 = 4 semaines, 10 = plus).

Choix propres à CascadeLab :

- L est la probabilité du lien estimé. I, T et la vitesse de croissance dépendent
  du **type de site touché** ([`config/impact.yaml`](../config/impact.yaml)) : ce
  sont des hypothèses de départ, à calibrer.
- t est le temps écoulé depuis que la panne atteint la cible (instant observé
  moins la somme des délais du chemin) ; avant, I(t) = 0.
- Les minutes sont converties sur l'échelle 1–10 par interpolation linéaire entre
  les bornes de l'article.
- Un chemin qui part d'un site touché par un événement local commence avec L = 1.

## Limites

- Les liens et leurs valeurs (probabilité, délai) sont estimés, pas observés.
- Les liens sont tirés indépendamment les uns des autres.
- L'escalade (réparation allongée) et les états crise / réparation ne sont pas
  encore simulés.
- Neo4j (exploration en Cypher) viendra plus tard ; le moteur ne dépend que de
  l'export Parquet.
