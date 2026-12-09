# Moteur de cascade (étape 1)

```
cascadelab build --city lausanne                               sites + liens → graphe Parquet
cascadelab simulate scenarios/exemple-panne-poste.yaml         Monte-Carlo + risque
```

Le moteur prend un scénario (`scenarios/*.yaml`) et rend un `Impact`
(`cascadelab/core/model.py`), comme le fera le GNN à l'étape 3. Chaque run est
enregistré dans `data/runs/<run>/` avec le scénario, la graine et la version
des données : relancer `scenario.yaml` de ce dossier redonne le même résultat.

**Règle du projet : seulement des méthodes publiées.** Chaque formule et chaque
paramètre ci-dessous cite sa source. Ce qui n'en a pas est signalé dans
« Ce qui n'a pas encore de source ».

## 1. Probabilité de panne : Monte-Carlo

Code : [`cascadelab/engine/monte_carlo.py`](../cascadelab/engine/monte_carlo.py).

| Étape | Formule | Source |
|---|---|---|
| Chaque lien u → v transmet la panne avec la probabilité p_uv, tiré une fois par tirage | Bernoulli(p_uv) | Modèle en cascade indépendante : Kempe, Kleinberg, Tardos (2003) |
| Instant de panne de v sur les liens tirés | t_v = min_{chemins q} Σ_{(j,l)∈q} d_jl | Propriété du plus court chemin, Du et al. (2013), éq. 3 (ici délais fixes) |
| Calcul de ce plus court chemin | relaxations t ← min(t0, t_u + d_uv) jusqu'à stabilité | Bellman (1958) |
| Groupe redondant : v tombe quand moins de θ sources marchent | f_v = min(f_v, 1[Σ f_i ≥ θ]) | Mühlhofer et al. (2023) |
| Instant de panne d'un groupe de n liens | (n − θ + 1)-ième plus petit temps d'arrivée | Système k-sur-n, Barlow et Proschan (1975) |
| Groupe avec moins de n sources que θ | hors service dès le départ, signalé à part | Mühlhofer et al. (2023), annexe A |
| Événement local : tous les sites du rayon tombent en même temps | panne à cause commune | Rinaldi, Peerenboom, Kelly (2001) |
| Probabilité de panne | P̂(v) = k_v / N | Estimateur Monte-Carlo d'une proportion |
| Intervalle de confiance à 95 % | (p̂ + z²/2N ± z·√(p̂(1−p̂)/N + z²/4N²)) / (1 + z²/N) | Wilson (1927), recommandé par Brown, Cai, DasGupta (2001) |
| Site « le plus relié » dans un scénario | plus grand degré sortant | Centralité de degré, Freeman (1978) |

Le test `test_monte_carlo_retombe_sur_la_formule_exacte` vérifie que, sur deux
chemins indépendants, le résultat retombe sur P(v) = 1 − ∏_chemins (1 − ∏_liens p).

## 2. Risque des chemins

Code : [`cascadelab/engine/risk.py`](../cascadelab/engine/risk.py).

Pour un chemin de cascade Y0 → Y1 → … → Yn :

| | Formule | Source |
|---|---|---|
| Probabilité du chemin | L_{Y0..Yn} = ∏_{i=0}^{n−1} L_{Yi,Yi+1} | Kotzanikolaou et al. (2013) ; Stergiopoulos et al. (2016) |
| Risque d'ordre n | R_{Y0..Yn} = L_{Y0..Yn} · I_{Yn−1,Yn} | idem, éq. 1 |
| Risque cumulé | DR_{Y0..Yn} = Σ_{i=1}^{n} R_{Y0..Yi} | idem, éq. 2 |
| Impact lent | I(t) = I^(t/T) | Stergiopoulos et al. (2016), éq. 4 |
| Impact linéaire | I(t) = I · t / T | idem |
| Impact rapide | I(t) = I · log_T(t) | idem |
| Après T | I(t) = I | idem |
| Échelles | I de 1 à 9 ; t et T en classes 1 à 10 (15 min, 1 h, 3 h, 12 h, 24 h, 48 h, 1 sem., 2 sem., 4 sem., plus) | idem |

L est la probabilité du lien. t est le temps écoulé depuis la panne de départ,
ramené à la classe de l'article qui le contient (pas d'interpolation).

### Paramètres d'impact ([`config/impact.yaml`](../config/impact.yaml))

Chaque valeur doit citer sa source (un test le vérifie). Aujourd'hui :

- **I = 9 pour tous les types de sites.** L'OFPP classe l'importance de la
  fonction de tous les sous-secteurs touchés (électricité, eau, télécoms, soins
  médicaux et hôpitaux, organisations d'urgence) au même niveau, « très haute »
  (OFPP 2017, tableau 6). Comme I est le même partout, sa valeur ne change pas le
  classement des chemins, qui dépend alors seulement des probabilités des liens.
- **Pas de croissance dans le temps (T, vitesse).** Aucune source publique ne
  les donne pour ces sites. L'impact est donc constant : c'est le modèle statique
  de Kotzanikolaou et al. (2013). Les fonctions de Stergiopoulos sont codées et
  testées, et s'activeront dès qu'une source fournira T et la vitesse.

## Ce qui n'a pas encore de source

- **Probabilité et délai de chaque lien** (`probability`, `delay_min`). Ils
  viennent de l'estimation des liens ([liens automatiques](liens-automatiques.md)).
  Aucune valeur publiée n'existe pour Lausanne : les règles écrivent donc
  p = 1 et un délai nul, et le moteur redonne la cascade déterministe de
  Mühlhofer et al. (2023), à flux binaires. Le tirage de Bernoulli et les délais
  restent dans le moteur pour le jour où une source fournira ces valeurs.
- Le moteur ne fixe lui-même aucun de ces nombres.

## Limites

- Les liens sont tirés indépendamment les uns des autres (hypothèse du modèle
  en cascade indépendante).
- L'escalade (réparation allongée) et les états crise / réparation ne sont pas
  encore simulés.
- Neo4j (exploration en Cypher) viendra plus tard ; le moteur ne dépend que de
  l'export Parquet.

## Références

- Barlow, R. E., Proschan, F. (1975). *Statistical Theory of Reliability and Life Testing.* Holt, Rinehart and Winston.
- Bellman, R. (1958). On a routing problem. *Quarterly of Applied Mathematics* 16(1):87–90. https://doi.org/10.1090/qam/102435
- Brown, L. D., Cai, T. T., DasGupta, A. (2001). Interval estimation for a binomial proportion. *Statistical Science* 16(2):101–133. https://doi.org/10.1214/ss/1009213286
- Du, N., Song, L., Gomez-Rodriguez, M., Zha, H. (2013). Scalable influence estimation in continuous-time diffusion networks. *NeurIPS 2013.* https://arxiv.org/abs/1311.3669
- Freeman, L. C. (1978). Centrality in social networks: conceptual clarification. *Social Networks* 1(3):215–239. https://doi.org/10.1016/0378-8733(78)90021-7
- Kempe, D., Kleinberg, J., Tardos, É. (2003). Maximizing the spread of influence through a social network. *KDD 2003*, 137–146. https://doi.org/10.1145/956750.956769
- Kotzanikolaou, P., Theoharidou, M., Gritzalis, D. (2013). Assessing n-order dependencies between critical infrastructures. *Int. J. Critical Infrastructures* 9(1/2):93–110. https://doi.org/10.1504/IJCIS.2013.051606
- Mühlhofer, E., Koks, E. E., Kropf, C. M., Sansavini, G., Bresch, D. N. (2023). A generalized natural hazard risk modelling framework for infrastructure failure cascades. *Reliability Engineering & System Safety* 234:109194. https://doi.org/10.1016/j.ress.2023.109194
- OFPP (2017). *Méthode d'élaboration de l'inventaire des infrastructures critiques (inventaire SKI).* Office fédéral de la protection de la population. https://www.babs.admin.ch/dam/fr/sd-web/j4TnpzTrwPfr/20170224_methodeskiinventar-fr.pdf
- Rinaldi, S. M., Peerenboom, J. P., Kelly, T. K. (2001). Identifying, understanding, and analyzing critical infrastructure interdependencies. *IEEE Control Systems Magazine* 21(6):11–25. https://doi.org/10.1109/37.969131
- Stergiopoulos, G., Kotzanikolaou, P., Theocharidou, M., Lykou, G., Gritzalis, D. (2016). Time-based critical infrastructure dependency analysis for large-scale and cross-sectoral failures. *IJCIP* 12:46–60. https://doi.org/10.1016/j.ijcip.2015.12.002
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *JASA* 22(158):209–212. https://doi.org/10.1080/01621459.1927.10502953
