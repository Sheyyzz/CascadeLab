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

## 3. Durée des pannes et remise en service

Code : [`cascadelab/engine/reparation.py`](../cascadelab/engine/reparation.py),
étape 6 de [`monte_carlo.py`](../cascadelab/engine/monte_carlo.py).
Valeurs : [`config/reparation.yaml`](../config/reparation.yaml), rangées par pays
(clé `country` de `config/defaults.yaml`), donc communes à toutes les villes suisses.

| | Formule | Source |
|---|---|---|
| Durée moyenne d'une interruption pour un consommateur touché | CAIDI = SAIDI / SAIFI | IEEE Std 1366-2022 (norme payante, non lue) ; définition libre d'accès : UIT (2017), U4SSC, p. 55 |
| Valeurs suisses, coupures **non planifiées**, 2024 | SAIDI = 10 min, SAIFI = 0,18 → CAIDI ≈ 55,6 min | ElCom (2025), rapport 2024 |
| Fourchette due à l'arrondi des valeurs publiées | 9,5 / 0,185 ≈ 51,4 min à 10,5 / 0,175 = 60 min | demi-unité du dernier chiffre publié |
| État d'un site | en panne tant qu'une source simple l'est, ou qu'au moins n − θ + 1 sources de son groupe le sont | flux binaires, Mühlhofer et al. (2023) |
| Retour d'une source vers v | même délai d_uv que la panne | même lien, même délai (aucune autre valeur publiée) |

Durée d'une panne de départ (`duration_min` dans le scénario, en minutes) :

1. donnée dans le scénario : utilisée telle quelle et affichée comme « valeur du
   scénario » (ex. une crise choisie par l'utilisateur), `null` = inconnue ;
2. sinon, la durée publiée pour la couche du site : CAIDI de l'ElCom pour la
   couche `energie` ;
3. sinon, inconnue : le site reste en panne jusqu'à l'horizon, comme avant.

Un événement local (`events`) a une durée seulement si le scénario en donne une.

Pourquoi les coupures non planifiées : les coupures planifiées sont des travaux
annoncés, pas des pannes. Le total 2024 (21 min / 0,34 ≈ 62 min) mélange les
deux et n'est pas utilisé.

Ce que le CAIDI ne dit pas : c'est une moyenne nationale, sur tous les niveaux de
réseau, vue par les consommateurs finaux (coupures ≥ 3 min, 91 principaux
gestionnaires). Il ne donne ni la durée d'une avarie lourde sur un poste > 36 kV
ni une valeur propre à une ville. Pour ces cas, le scénario donne sa propre durée.

Calcul : quand une panne a une durée, le moteur suit les changements d'état dans
l'ordre du temps (simulation à événements discrets), tirage par tirage ; les
tirages identiques ne sont calculés qu'une fois. Une panne qui ne se chevauche
pas avec une autre ne fait donc plus tomber un site redondant (N-1). Sans durée,
le résultat est exactement celui du calcul vectorisé (un test le vérifie).

Résultats dans l'`Impact` : `restored_at_min` (instant médian du retour, sur les
tirages où le site tombe puis revient avant l'horizon) et `restored_share` (part
de ces tirages parmi ceux où il tombe). La carte les affiche dans la fiche du site.

### Écarté faute de source officielle

- Autonomie des groupes électrogènes des hôpitaux (24 à 72 h) : aucune source
  publiée. La page du CHUV donne 6 000 kVA de secours et un retour du courant en
  15 s, mais pas d'autonomie.
- « 50 h » des directives cantonales : c'est la limite annuelle de
  fonctionnement des groupes de secours (ordonnance sur la protection de l'air,
  rappelée par l'OFEN), pas une autonomie.
- 48 h de panne majeure d'un poste > 36 kV, 1 h d'éclairage de secours, autonomie
  des batteries d'antennes, réserves d'eau : aucune source officielle trouvée.

## 4. Couches masquées hors du calcul (option de la carte)

Onglet Scénario, interrupteur « Ignorer les couches masquées » (coupé par défaut).
Quand il est coché, les couches à l'œil fermé dans l'onglet Couches ne comptent plus :

- les sites des types masqués (ou « Hors zone ») gardent leur place dans le graphe,
  mais tous leurs liens sont retirés : ils ne tombent pas et ne transmettent rien ;
- « Population » masquée : les hectares ne sont pas comptés dans les personnes touchées ;
- « Liens » masqués en entier : aucun lien, la panne reste sur les sites de départ ;
- un événement local qui couvre un site masqué ne le compte pas non plus.

Le résultat (`simulation.json`, champ `exclus`), la chronologie, les chiffres et le
briefing (rubrique Limites) suivent. Ce n'est pas une méthode publiée : c'est un
filtre d'affichage appliqué au graphe, pour explorer « et si cette couche n'existait
pas ». Attention : au lancement, « Hors zone » est masqué, donc les postes > 36 kV
hors de la zone qui alimentent les hôpitaux sont retirés si l'option est cochée.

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
- Une seule durée publiée (électricité). Les autres couches n'ont pas de durée
  par défaut. Le secours interne des sites (groupes, onduleurs) n'est pas
  modélisé tant qu'aucune autonomie n'est publiée.
- Neo4j (exploration en Cypher) viendra plus tard ; le moteur ne dépend que de
  l'export Parquet.

## Références

- Barlow, R. E., Proschan, F. (1975). *Statistical Theory of Reliability and Life Testing.* Holt, Rinehart and Winston.
- Bellman, R. (1958). On a routing problem. *Quarterly of Applied Mathematics* 16(1):87–90. https://doi.org/10.1090/qam/102435
- Brown, L. D., Cai, T. T., DasGupta, A. (2001). Interval estimation for a binomial proportion. *Statistical Science* 16(2):101–133. https://doi.org/10.1214/ss/1009213286
- ElCom (2025). *Qualité de l'approvisionnement en électricité en 2024.* Commission fédérale de l'électricité, Berne. https://www.elcom.admin.ch/dam/fr/sd-web/t9b4bwV7G7NG/322-000001_BE_Stromversorgungsqualitat_2024_f.pdf
- Du, N., Song, L., Gomez-Rodriguez, M., Zha, H. (2013). Scalable influence estimation in continuous-time diffusion networks. *NeurIPS 2013.* https://arxiv.org/abs/1311.3669
- Freeman, L. C. (1978). Centrality in social networks: conceptual clarification. *Social Networks* 1(3):215–239. https://doi.org/10.1016/0378-8733(78)90021-7
- IEEE (2022). *IEEE Std 1366-2022, Guide for Electric Power Distribution Reliability Indices.* https://standards.ieee.org/ieee/1366/7243/
- UIT (2017). *Collection Methodology for Key Performance Indicators for Smart Sustainable Cities* (U4SSC), p. 55. https://www.itu.int/en/publications/Documents/tsb/2017-U4SSC-Collection-Methodology/files/basic-html/page55.html
- Kempe, D., Kleinberg, J., Tardos, É. (2003). Maximizing the spread of influence through a social network. *KDD 2003*, 137–146. https://doi.org/10.1145/956750.956769
- Kotzanikolaou, P., Theoharidou, M., Gritzalis, D. (2013). Assessing n-order dependencies between critical infrastructures. *Int. J. Critical Infrastructures* 9(1/2):93–110. https://doi.org/10.1504/IJCIS.2013.051606
- Mühlhofer, E., Koks, E. E., Kropf, C. M., Sansavini, G., Bresch, D. N. (2023). A generalized natural hazard risk modelling framework for infrastructure failure cascades. *Reliability Engineering & System Safety* 234:109194. https://doi.org/10.1016/j.ress.2023.109194
- OFPP (2017). *Méthode d'élaboration de l'inventaire des infrastructures critiques (inventaire SKI).* Office fédéral de la protection de la population. https://www.babs.admin.ch/dam/fr/sd-web/j4TnpzTrwPfr/20170224_methodeskiinventar-fr.pdf
- Rinaldi, S. M., Peerenboom, J. P., Kelly, T. K. (2001). Identifying, understanding, and analyzing critical infrastructure interdependencies. *IEEE Control Systems Magazine* 21(6):11–25. https://doi.org/10.1109/37.969131
- Stergiopoulos, G., Kotzanikolaou, P., Theocharidou, M., Lykou, G., Gritzalis, D. (2016). Time-based critical infrastructure dependency analysis for large-scale and cross-sectoral failures. *IJCIP* 12:46–60. https://doi.org/10.1016/j.ijcip.2015.12.002
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *JASA* 22(158):209–212. https://doi.org/10.1080/01621459.1927.10502953
