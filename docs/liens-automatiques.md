# Liens automatiques entre sites

`cascadelab liens` relit `data/processed/<ville>/<zone>/nodes.geojson` et écrit
`dependencies.geojson` : une ligne (LineString) par lien, de la source vers la
cible. Aucun lien n'est saisi à la main. Les règles sont dans
[`config/dependency_rules.yaml`](../config/dependency_rules.yaml), communes à
toutes les villes ; le code dans
[`cascadelab/pipeline/dependencies/rules.py`](../cascadelab/pipeline/dependencies/rules.py).

## D'où viennent les règles

Mühlhofer, Koks, Kropf, Sansavini, Bresch (2023), *A generalized natural hazard
risk modelling framework for infrastructure failure cascades*, RESS 234:109194.
Ils relient des données OSM sans réseau public de distribution avec une table de
dépendances : pour chaque paire (type source, type cible), une condition de lien
(distance à vol d'oiseau ou le long d'un réseau), un seuil, un nombre de liens
et un seuil de fonctionnement. Les formules ci-dessous suivent leur code publié
(module `networks` de [CLIMADA Petals](https://github.com/CLIMADA-project/climada_petals)).
Les seuils numériques de leur annexe C.1.3 n'ont pas encore été repris : nos
valeurs sont des hypothèses de départ.

| Notre champ | Leur colonne | Rôle |
|---|---|---|
| `link_condition` | `link_condition` | `distance` (vol d'oiseau) ou `distance_route` (`distance_via`, étape 2) |
| `max_distance_m` | `link_thresh` | D_max, pas de lien au-delà |
| `n_links` | `n_links` | k, nombre de sources reliées à chaque cible |
| `min_sources` | `thresh_func` | θ, capacité minimale reçue pour rester en marche |

## Formules

**Distance** (haversine, R = 6 371 km, φ latitude, λ longitude) :

    d(i, j) = 2R · arcsin √( sin²(Δφ/2) + cos φᵢ · cos φⱼ · sin²(Δλ/2) )

**Candidats et liens.** Pour une cible j :

    S(j) = { sources i : d(i, j) ≤ D_max }, triées par distance croissante d₁ ≤ d₂ ≤ …

j est relié à ses k premiers candidats. `n_links: 1` donne « la plus proche »,
`n_links: all` donne « toutes les sources proches ». Égalités départagées par
l'identifiant : mêmes données, mêmes liens.

**Redondance** (appliquée par le moteur, d'après Mühlhofer et al.). Les liens
d'une cible créés par une même règle forment un groupe (`group`). Avec
fᵢ ∈ {0, 1} l'état de la source (1 = en marche) et cᵢ = 1 sa capacité :

    fⱼ(t+1) = min( fⱼ(t), 𝟙[ Σ_{i ∈ groupe} fᵢ(t) · cᵢ ≥ θⱼ ] )

Avec k = 2 et θ = 1, la cible tombe seulement si ses deux sources tombent.
θ est plafonné au nombre de sources trouvées.

**Confiance** (notre ajout, pas dans l'article). Un lien estimé est d'autant
plus sûr que la source choisie est nettement plus proche que la suivante :

    k plus proches :        c = c_max · max(0, 1 − d_k / d*_{k+1})
    toutes dans le rayon :  cᵢ = c_max · (1 − dᵢ / D_max)

c_max = `confidence_max` (0,5 pour un lien estimé ; 1 sera réservé aux liens
issus d'une donnée publique, par ex. le réseau > 36 kV de l'OFEN). Deux postes à
égale distance donnent c = 0 : on ne sait pas lequel dessert le site.

**Effet de bord.** La zone de démo est un cercle de rayon r. Une source hors zone
est au moins à r_bord = r − ‖xⱼ − centre‖ de la cible. On prend donc

    d*_{k+1} = min(d_{k+1}, r_bord)

et le lien est marqué `near_edge` si r_bord < d_k : un site hors zone pourrait
être plus proche, la confiance baisse en conséquence.

## Format de sortie

Propriétés de chaque ligne = champs de `Dependency` (`cascadelab/core/model.py`),
lus par le moteur : `source`, `target`, `type`, `effect`, `probability`,
`delay_min`, `states`, `rule`, `estimated`, `confidence`, `group`, `min_sources`.
En plus, pour expliquer le lien sur la carte : `origin` (`estime` ou `donnee`),
`distance_m`, `rank` (1 = la plus proche), `near_edge`.

## Limites connues

- La proximité ne dit pas quel poste dessert vraiment un bâtiment : le réseau de
  distribution n'est pas public. D'où la confiance plafonnée à 0,5.
- Les règles peuvent surestimer les pannes (Mühlhofer et al. le notent aussi) :
  prévoir des tests de sensibilité sur D_max, k et θ.
- `distance_route` attend la couche routes (étape 2) ; la règle est ignorée d'ici là.
