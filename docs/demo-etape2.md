# Démo de fin d'étape 2

Le plan fixe cette démo : **« Cascade à l'échelle de Lausanne, avec le nombre de
personnes touchées »**. Ce document la déroule pas à pas : les commandes, ce qu'on
montre à l'écran et ce qu'on dit, limites comprises. Durée : 5 à 7 minutes.

Scénario : [`scenarios/demo-etape2.yaml`](../scenarios/demo-etape2.yaml). Le poste
électrique le plus relié de la ville tombe à 0 min (choisi par sélecteur, sans
identifiant écrit à la main) et revient après la durée publiée par l'ElCom. Graine
fixe : relancer le fichier redonne le même résultat.

> **Démo locale seulement.** La carte montre les vraies positions des sites. Règle
> du projet ([SECURITY.md](../SECURITY.md)) : pas de carte des points faibles en
> public. Une vidéo ou des captures à publier attendent les données floutées de
> `data/demo/` (`publication.blur_m` dans `config/defaults.yaml`, pas encore codé).

## 0. Préparer (une fois, avant la démo)

PC Windows, PowerShell, Firefox (Chrome n'a pas WebGL sur ce PC, la 3D en a besoin).
Ouvrir un **nouveau** terminal, pour qu'il voie `uv` dans le PATH.

```powershell
cd "D:\HP\Documents\CascadeLab Project\CascadeLab"
git pull
uv sync
uv run cascadelab fetch --city lausanne --zone ville   # sites de toute la commune (quelques minutes)
uv run cascadelab liens                                # liens estimés par règles
uv run cascadelab build                                # graphe Parquet
uv run cascadelab simulate scenarios/demo-etape2.yaml  # la cascade
uv run cascadelab map --sans-ouvrir                    # copier l'URL affichée dans Firefox
```

Sans `--zone`, `liens`, `build`, `simulate` et `map` reprennent la zone du dernier
`fetch` (ici la ville entière). Les jeux nationaux (OFEN, OFCOM, GTFS, OFSP) se
téléchargent une fois dans `data/raw/_commun/` ; ensuite `fetch --offline` suffit.

Avant de commencer : noter les chiffres de la sortie de `simulate` (poste choisi,
nombre de sites touchés, personnes touchées), pour les dire sans les lire.

## 1. Le problème (30 s)

**Montrer** : la carte en 2D, couches Énergie, Santé et Liens (affichage de départ).

**Dire** : « Les infrastructures d'une ville dépendent les unes des autres. Une
panne d'électricité coupe une clinique, une station de pompage, des antennes. Ces
liens ne sont pas publics. CascadeLab les estime à partir de données publiques et
simule la cascade. »

## 2. Les données (1 min)

**Montrer** : le mode « Données » de l'en-tête (sources, licences, liens par règle,
version des données).

**Dire** : « Tout vient de sources publiques suisses : OSM pour l'énergie, la santé
et l'eau ; l'OFEN pour les postes de plus de 36 kV ; l'OFCOM pour les antennes ;
l'horaire national (GTFS) pour les transports ; l'OFS pour la population par
hectare. Les hôpitaux OSM sont vérifiés avec la liste officielle de l'OFSP. »

Puis, dans Couches, allumer Eau, Télécoms, Population (l'œil), et passer en **3D**
(bâtiments swisstopo, relief).

## 3. Les liens estimés (1 min)

**Montrer** : clic sur un hôpital, puis survol d'un lien de sa fiche (« Dépend de »).

**Dire** : « Chaque lien dit s'il est une donnée ou une estimation, et par quelle
règle. Les règles reprennent celles de Mühlhofer et al. (2023, Table C.3) : une
antenne, une station de pompage ou un hectare dépend du poste le plus proche. Un
hôpital est relié aux deux postes de plus de 36 kV les plus proches et ne tombe
que si les deux tombent (N-1) : c'est une hypothèse de travail, appuyée sur les
conditions de raccordement moyenne tension des SiL (art. 6 et 9.3.3). »

## 4. La panne (2 min)

**Montrer** : la sortie de `simulate` dans le terminal, puis la carte (dernière
simulation chargée) : colonne Cascade à droite, frise en bas.

**Dire** : « Le poste le plus relié de la ville tombe à 0 min. » Lancer la
**frise** (bouton lecture). « Les sites qui en dépendent tombent en même temps :
antennes, stations de pompage, cliniques, hectares. »

- Colonne Cascade, vue **Chronologie** : d'où vient chaque panne (source → cible).
- Vue **Liens activés** : les liens qui ont transmis la panne, avec leur règle.
- Les hôpitaux reliés à ce poste restent en service si leur second poste marche
  (N-1) : le montrer sur la fiche de l'hôpital.

## 5. Les personnes touchées (1 min)

**Montrer** : le chiffre « personnes touchées » de la colonne Cascade et les
hectares orange pâle (couche Population).

**Dire** : « Une personne est touchée si son hectare perd l'électricité, ou si
l'hôpital le plus proche par la route tombe (Mühlhofer et al. 2023, nœuds
"people"). Le chiffre est une fourchette : l'OFS publie "3" pour une case de 1 à 3
habitants, pour protéger les données. »

## 6. La remise en service (30 s)

**Montrer** : avancer la frise jusqu'au retour du poste ; les sites reviennent.

**Dire** : « La durée vient de l'ElCom : pour 2024, les coupures non planifiées
donnent SAIDI = 10 min et SAIFI = 0,18, donc CAIDI = 10 / 0,18 ≈ 56 min, la durée
moyenne d'une coupure pour un client touché. Les sites dépendants reviennent avec
leur poste. »

## 7. Les limites, dites franchement (1 min)

- **Liens estimés.** Le réseau de distribution des SiL n'est pas public : le
  dernier niveau (poste de quartier → bâtiment) est une estimation, confiance
  faible. Les règles peuvent surestimer les pannes (Mühlhofer et al. 2023).
- **Cascade instantanée.** Aucune probabilité ni aucun délai publiés pour ces
  liens : p = 1 et délai 0, comme la cascade déterministe de Mühlhofer et al.
  Les 1 000 tirages Monte-Carlo donnent donc tous le même résultat ; ils serviront
  quand des valeurs sourcées existeront. La fourchette des personnes touchées vient
  du masquage de l'OFS, pas du hasard.
- **Pas de secours interne.** Groupes électrogènes et onduleurs ne sont pas
  modélisés : aucune autonomie publiée.
- **Règle santé → antennes (40 km) désactivée.** Valeur de la Floride, qualifiée
  de « sophisticated guess » par les auteurs ; à Lausanne elle relie chaque hôpital
  à ~3 000 antennes (voir README, « Points à revoir »).
- **Eau potable → poste le plus proche** : la table de Mühlhofer ne couvre que les
  eaux usées ; on applique la même règle, c'est signalé.
- **Une seule durée publiée** (électricité). Les autres couches restent en panne
  tant que leur source l'est.

## 8. La suite (15 s)

« Étape 3 : un GNN entraîné sur ces simulations, comparé au Monte-Carlo, et un LLM
local qui rédige la note de crise. Étape 4 : une attaque dans un cyber range isolé
déclenche cette même cascade. »

## Si quelque chose ne marche pas

| Problème | Que faire |
|---|---|
| `uv` introuvable | ouvrir un nouveau terminal (le PATH est lu à l'ouverture) |
| `fetch` : source injoignable | réessayer plus tard (serveurs Overpass chargés), ou `fetch --offline` si les données brutes sont déjà là |
| Port 8000 occupé | `uv run cascadelab map --port 8001 --sans-ouvrir` |
| La carte n'a pas de simulation | relancer `simulate` : `fetch` et `liens` effacent l'ancienne |
| Bâtiments 3D absents | la 2D marche sans eux ; il faut l'accès à `3d.geo.admin.ch` |

## Références

- Mühlhofer, E., Koks, E. E., Kropf, C. M., Sansavini, G., Bresch, D. N. (2023).
  A generalized natural hazard risk modelling framework for infrastructure failure
  cascades. *Reliability Engineering & System Safety* 234:109194.
  https://doi.org/10.1016/j.ress.2023.109194
- ElCom (2025). *Qualité de l'approvisionnement en électricité en 2024.*
  https://www.elcom.admin.ch/dam/fr/sd-web/t9b4bwV7G7NG/322-000001_BE_Stromversorgungsqualitat_2024_f.pdf
- Autres sources des données : [docs/sources.md](sources.md) ; formules du moteur :
  [docs/moteur.md](moteur.md) ; règles des liens :
  [docs/liens-automatiques.md](liens-automatiques.md).
