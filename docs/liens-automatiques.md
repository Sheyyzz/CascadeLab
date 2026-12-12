# Liens automatiques entre sites

`cascadelab liens` relit `data/processed/<ville>/<zone>/nodes.geojson` et écrit
`dependencies.geojson` : une ligne (LineString) par lien, de la source vers la
cible. Aucun lien n'est saisi à la main. Les règles sont dans
[`config/dependency_rules.yaml`](../config/dependency_rules.yaml), communes à
toutes les villes ; le code dans
[`cascadelab/pipeline/dependencies/rules.py`](../cascadelab/pipeline/dependencies/rules.py).

**Règle du projet : seules des méthodes publiées sont utilisées.** Chaque élément
ci-dessous indique sa source. Les valeurs numériques (rayons, probabilités, délais)
sont des paramètres, pas des méthodes : ce sont des hypothèses de départ, à calibrer.
Faute de valeurs publiées pour la probabilité et le délai d'un lien, la cascade reste
déterministe comme dans [M23] : `probability = 1`, `delay_min = 0`.

## Sources

- **[M23]** Mühlhofer, Koks, Kropf, Sansavini, Bresch (2023). *A generalized natural
  hazard risk modelling framework for infrastructure failure cascades.* RESS
  234:109194. Libre accès (CC BY 4.0) : https://doi.org/10.1016/j.ress.2023.109194
  Annexe (Tables C.3 à C.8) lue dans le préprint :
  https://eartharxiv.org/repository/object/3346/download/6688/
- **[CLIMADA]** Code des mêmes auteurs : module `networks` de CLIMADA Petals,
  [`graph_calcs.py`](https://github.com/CLIMADA-project/climada_petals/blob/f8c76fe1f359ec3545203b0c3099261fc7be9065/climada_petals/engine/networks/graph_calcs.py)
  (PR #192, version lue le 9 déc. 2026).
- **[R01]** Rinaldi, Peerenboom, Kelly (2001), IEEE Control Systems Magazine 21(6):11–25.
  Voir [ADR 0005](adr/0005-typologie-rinaldi.md).
- **[S16]** Stergiopoulos et al. (2016), IJCIP 12:46–60 (propagation avec probabilités et délais).
- **[T11]** Thiessen (1911). *Precipitation averages for large areas.* Monthly Weather
  Review 39(7):1082–1084.
- **[O00]** Okabe, Boots, Sugihara, Chiu (2000). *Spatial Tessellations: Concepts and
  Applications of Voronoi Diagrams*, 2ᵉ éd., Wiley.
- **[S84]** Sinnott (1984). *Virtues of the Haversine.* Sky and Telescope 68(2):159.
- **[D59]** Dijkstra (1959). *A note on two problems in connexion with graphs.*
  Numerische Mathematik 1:269–271.
- **[B17]** Boeing (2017). *OSMnx: New methods for acquiring, constructing, analyzing,
  and visualizing complex street networks.* Computers, Environment and Urban Systems
  65:126–139 (fonction `nearest_nodes` : nœud du réseau le plus proche d'un point).

## Méthode, élément par élément

| Élément | Ce que fait CascadeLab | Source |
|---|---|---|
| Distance | haversine (ci-dessous) | [S84] |
| Seuil de distance | pas de lien au-delà de D_max = `max_distance_m` | [M23] §2.1.3 règle IV, Table 1 « Distance Threshold » |
| Distance en cercle ou par la route | `link_condition: distance` ou `distance_route` | [M23] Table 1 « Distance Threshold » |
| Distance par la route | plus court chemin sur les routes OSM (Dijkstra) entre les nœuds routiers les plus proches de la source et de la cible | [M23] Table 1, Table B.1, annexe C.1.3 ; [D59] ; rattachement : [B17] |
| Source la plus proche (`n_links: 1`) | zone de desserte de Voronoï / Thiessen : chaque cible va à la source la plus proche | [M23] règle III (dépendance « unique ») ; [T11] ; [O00] |
| Toutes les sources proches (`n_links: all`) | dépendance redondante | [M23] règle III, Table 1 « Redundancy » |
| k plus proches (`n_links: k`) | généralisation des deux cas | [CLIMADA] `link_vertices_closest_k`, colonne `n_links` |
| Repli (`repli: true`) | si aucune source n'est à moins de D_max, la source la plus proche, sans seuil ; lien marqué `repli` | [M23] annexe C, sous la Table C.3 : « target elements are linked to the closest element of the respective source type, irrespective of its distance » |
| Seuil de fonctionnement θ (`min_sources`) | la cible tombe si la capacité reçue est < θ | [M23] §2.1.3 (T_jk), §2.1.4, annexe A étape 5 ; [CLIMADA] l. 1323–1358 |
| Type et effet du lien | physique / cyber / logique ; panne / escalade | [R01] |
| Probabilité et délai | champs du modèle (couplage serré ou lâche) ; valeurs : `probability = 1`, `delay_min = 0`, cascade déterministe faute de valeurs publiées | champs : [R01], [S16] ; valeurs : [M23] règle V (flux binaires) |

## Formules

**Distance** [S84], R = 6 371 km, φ latitude, λ longitude :

    d(i, j) = 2R · arcsin √( sin²(Δφ/2) + cos φᵢ · cos φⱼ · sin²(Δλ/2) )

**Candidats et liens** [M23, CLIMADA]. Pour une cible j :

    S(j) = { sources i : d(i, j) ≤ D_max }, triées par distance croissante

Avec `link_condition: distance_route`, d(i, j) est la longueur du plus court chemin
sur le réseau routier [M23, Table 1 : « the shortest path via road edges connecting
source and target nodes must not exceed the specified threshold »], calculée avec
l'algorithme de Dijkstra [D59] comme dans [M23, annexe C.1.3]. Le réseau est un
graphe de carrefours (nœuds) et de rues (arêtes) [M23, Table B.1], arêtes pondérées
par leur longueur (haversine). Chaque site est rattaché au nœud routier le plus
proche [B17] ; le papier ne dit pas comment il rattache les sites, c'est notre choix,
et la distance de rattachement n'est pas ajoutée au trajet. Pas de chemin, ou un
chemin plus long que D_max : pas de lien.

j est relié à ses k premiers candidats. Avec k = 1, les cibles reliées à une même
source forment sa cellule de Voronoï (restreinte au rayon D_max) [T11, O00].
Les égalités de distance sont départagées par l'identifiant du site : ce n'est pas
un choix de modélisation, seulement pour que les mêmes données donnent les mêmes liens.

**Repli** [M23, annexe C]. Une règle avec `repli: true` (cliniques, secours) traite à part la cible dont S(j) est vide : elle est reliée à la source la
plus proche, quelle que soit sa distance, comme les règles sans seuil de [M23]
(Table C.3, « the closest element of the respective source type, irrespective of
its distance »). Sans repli, une cible sans lien est vue par le moteur comme
indépendante et ne tombe jamais, ce qui sous-estime la cascade (constaté à Montreux :
la Clinique La Prairie, à ~3,2 km du poste le plus proche, n'avait aucun lien). Le
repli ne joue que si rien n'est sous le seuil, et ne donne qu'une source (k = 1, θ = 1).
Les hôpitaux n'ont pas de repli : leur règle est sans seuil (choix du 12 déc. 2026),
chacun est relié aux 2 postes > 36 kV les plus proches, quelle que soit la distance,
ce qui garde le N-1 partout (à Berne, la Hirslanden Klinik Permanence, à Bümpliz,
n'avait aucun poste > 36 kV à moins de 3 km et ne recevait qu'un poste par repli).
Le poste choisi reste un poste de la règle et parmi les
sites récupérés : la marge de recherche autour de la zone vaut D_max, un poste plus
loin hors de la zone n'est pas connu. Pas de repli par la route (`distance_route`) :
le Dijkstra s'arrête à D_max.

**Redondance et seuil** [M23 §2.1.4 et annexe A, CLIMADA]. Les liens d'une cible
créés par une même règle forment un groupe (`group`). Avec Fᵢ ∈ {0, 1} l'état de la
source (1 = en marche), Cᵢ = 1 sa capacité et T = θ :

    M_j = Σ_{i ∈ groupe} Fᵢ · Cᵢ
    Fⱼ  = min( Fⱼ, 𝟙[ M_j ≥ θ ] )          répété jusqu'à ce que F ne change plus

Avec k = 2 et θ = 1, la cible tombe seulement si ses deux sources tombent. Ce calcul
est fait par le moteur ; la règle fixe seulement k et θ. Si une cible a moins de
θ sources, elle est hors service dès le départ, comme dans [M23].

## Format de sortie

Propriétés de chaque ligne = champs de `Dependency` (`cascadelab/core/model.py`),
lus par le moteur : `source`, `target`, `type`, `effect`, `probability`,
`delay_min`, `states`, `rule`, `estimated`, `confidence`, `group`, `min_sources`.
En plus, pour expliquer le lien sur la carte : `origin` (`estime` ou `donnee`),
`distance_m`, `rank` (1 = la plus proche), `method`, `reference`, `repli`.

`repli` vaut `true` pour un lien de repli : sa méthode s'affiche « repli · au-delà
de 3 000 m » sur la carte (fiche, survol, onglet Données) et le site est cité dans les
limites du briefing.

`confidence` reste vide : aucun score de confiance n'est calculé tant qu'une
méthode publiée n'a pas été choisie. Un lien de repli est seulement étiqueté
« confiance faible », sans chiffre. Chaque lien garde son origine (`estimated`,
`origin`) et la règle qui l'a créé (`rule`).

## Écart avec l'article et limites connues

- Postes de quartier : chacun dépend du poste > 36 kV (jeu OFEN, ou poste OSM
  marqué > 36 kV, voir ci-dessous) le plus proche,
  sans seuil (règle `poste-quartier-depend-poste-ht`, sélecteur `attrs_not` pour
  exclure les postes OFEN des cibles). Le réseau moyenne tension est alimenté par les
  postes de transformation depuis la haute tension (C-MT, ci-dessous) ; son tracé
  n'est pas public, d'où la zone de Voronoï, source unique de [M23] (annexe C).
  Sans cette règle, la panne d'un poste > 36 kV ne touchait que les sites dont il
  était le poste le plus proche. Il n'y a pas de lien entre postes > 36 kV : le
  réseau 50/125 kV est maillé, et un modèle de connexité par les lignes OFEN ne
  change presque rien (voir « Comparaison avec des pannes réelles »).
- Postes OSM déjà marqués haute tension : le jeu OFEN est incomplet ou un poste OSM
  n'y est pas rapproché (ex. Berne, « Lastverteilerwerk Neubrück », osm:way/329659200,
  132 kV dans OSM, absent de l'OFEN). Sans correction, il était traité comme un poste
  de quartier et rattaché au poste OFEN le plus proche. Un poste OSM reçoit donc
  `tension: "> 36 kV"`, comme les postes OFEN, quand ses propres tags le disent
  (`cascadelab/pipeline/sources/osm.py`, `haute_tension`) :
  - `voltage` > 36 000 V, pour l'une au moins des valeurs séparées par « ; » (un poste
    qui transforme porte ses deux tensions, ex. « 132000;16000 »). Seuil = périmètre
    du jeu OFEN (« tension nominale supérieure à 36 kV ») ;
  - ou `substation=transmission` : poste du réseau de transport, en Suisse le réseau
    220/380 kV de Swissgrid (niveau de réseau 1) ;
  - ou l'extrémité d'une ligne > 36 kV du jeu OFEN tombe dans son contour OSM
    (`cascadelab/pipeline/clean/conflate.py`, voir docs/sources.md).

  Aucune déduction par le nom (« Unterwerk », « Umspannwerk »…) : un poste sans ces
  tags reste un poste de quartier. Effets : ce poste sort des cibles de
  `poste-quartier-depend-poste-ht` et devient une source, pour les postes de quartier
  comme pour les hôpitaux (même catégorie > 36 kV que l'OFEN). Limite : si un poste
  est à la fois dans l'OFEN et dans OSM sans être fusionné (point OFEN hors du contour
  OSM, ou poste OSM sans contour), il compte deux fois ; pour un hôpital, la règle N-1 peut alors choisir ces deux
  copies et surestimer la redondance. La fiche de la carte affiche alors la tension OSM
  (« 132 kV (OSM) »), pas « (OFEN) ».
- Hôpitaux : reliés seulement aux postes > 36 kV du jeu OFEN (sélecteur
  `attrs: {tension: "> 36 kV"}`), pas aux petits postes de quartier d'OSM. Source :
  SiL, [conditions de raccordement au réseau moyenne tension (C-MT)](https://www.Lausanne.ch/dam/jcr:5915ada2-dca5-4c76-9ffe-76eb0fda5325/conditions-raccordement-reseau-electricite-moyenne-tension-c-mt.pdf),
  art. 6 : l'accès à la moyenne tension est réservé aux usagers dont « la puissance
  souscrite soit supérieure ou égale à 1'000 kVA ». Un usager MT est alimenté par le
  réseau MT, lui-même alimenté par les postes de transformation depuis la haute tension.
  Hypothèse de travail : chaque hôpital dépasse 1'000 kVA (sa puissance n'est pas
  publiée). Pas de seuil de distance : les postes > 36 kV les plus proches, même
  loin. Le jeu OFEN étant incomplet (à Berne, aucun poste d'Energie Wasser Bern), le
  poste choisi peut être plus loin que le vrai poste ; les postes OSM avec `voltage`
  > 36 kV comblent une partie du manque.
- Hôpitaux : double raccordement N-1, `n_links: 2` et `min_sources: 1`
  (l'hôpital tombe seulement si ses deux postes tombent). C'est l'option « redondante »
  de [M23] (règle III), retenue aussi dans leur Table C.3 pour électricité → hôpitaux.
  C-MT art. 9.3.3 prévoit ces raccordements supplémentaires « en vue d'améliorer la
  sécurité d'approvisionnement ». Le raccordement réel des hôpitaux lausannois n'est
  pas public : c'est une hypothèse de travail. Variante de comparaison : `n_links: 1`.
- Cliniques : puissance non publiée, donc reliées à tous les postes, en simple
  raccordement (N) : `n_links: 1`, le poste le plus proche (zone de Voronoï). Aucune
  source ne justifie un double raccordement pour une clinique (choix du 9 déc. 2026).
  Variante de comparaison : `n_links: 2` (N-1).
  [M23] utilise un seuil de 0,6 pour l'électricité (part de la demande couverte) ;
  avec des sources comptées une à une, nous gardons θ = 1 source.
- [M23] §3.3 : ces règles « can […] propagate errors and over-estimate disruptions ».
  Prévoir des tests de sensibilité sur D_max, k et θ.
- Effet de bord : la zone de démo est un cercle. Pour qu'un site près du bord puisse
  être relié à une source située juste hors de la zone, `cascadelab fetch` cherche les
  sources d'une couche jusqu'à D_max au-delà du bord (le plus grand D_max des règles
  actives dont elle est la source). C'est la condition pour calculer S(j) exactement
  pour toute cible j de la zone. Ces sources sont marquées `hors_zone` et ne comptent
  pas dans les sites du quartier. Même chose pour la ville entière (`--zone ville`) :
  la zone est le contour officiel de la commune dans OSM (relation
  `boundary=administrative` de même nom et niveau que `osm_area`), un site est dans la
  commune s'il est dans ce contour (point dans le polygone, Shimrat 1962), et une
  source est gardée hors zone si elle est à moins de D_max du bord. Distance au bord :
  distance au segment le plus proche du contour, dans une projection
  équirectangulaire locale (Snyder 1987, *Map Projections: A Working Manual*, USGS
  Professional Paper 1395, p. 90), exacte au mètre près sur quelques kilomètres.
- Eau : stations de pompage et de traitement reliées au poste le plus proche
  (`pompage-depend-poste-proche`, `n_links: 1`). La dépendance elle-même est
  décrite dans [R01] (fig. 1 : l'électricité alimente les pompes et la commande des
  réseaux d'eau). Paramètres : [M23] Table C.3 (annexe), dépendance 10
  « power line → wastewater » : pas de redondance, pas de seuil de distance ; texte
  sous la table : « For dependencies where no distance thresholds are set, target
  elements are linked to the closest element of the respective source type,
  irrespective of its distance. » D'où `n_links: 1` et `max_distance_m: null`.
  Chaque station va au poste le plus proche parmi ceux que `fetch` a cherchés (la
  zone et sa marge, fixée par les autres règles). La table ne traite que les eaux
  usées : l'appliquer aussi à l'eau potable (pompage, traitement) est notre choix.
  Leur seuil de fonctionnement 0,6 (part de la demande couverte) n'est pas repris :
  avec une seule source comptée, θ = 1. Réservoirs : aucune règle, aucune source ne les fait
  dépendre directement de l'électricité.
- Télécoms : chaque station de téléphonie mobile (OFCOM) est reliée au poste le plus
  proche, sans seuil (`antenne-depend-poste-proche`, `n_links: 1`,
  `max_distance_m: null`). Paramètres : [M23] Table C.3, dépendance 1
  « power line → celltower » : pas de redondance, pas de seuil de distance (même
  phrase sous la table que pour l'eau). Seuil de fonctionnement 0,6 non repris, θ = 1.
- Santé ← télécoms : hôpitaux et cliniques reliés à **toutes** les stations à moins de
  40 km, et privés de réseau seulement si toutes tombent (`sante-depend-antennes`,
  `n_links: all`, `min_sources: 1`, type `cyber` au sens de [R01]). Paramètres : [M23]
  Table C.3, dépendance 5 « celltower → health » : redondance oui, seuil 40 000 m,
  seuil de fonctionnement 1. Texte : « Mobile communication is modelled to be provided
  from any source within distance thresholds, as connectivity can be established
  through any reachable cell site. » Les 40 km sont « a generous diameter of a cell
  site », fixés par « sophisticated guess » puis calés pour que l'accès aux services
  dépasse 99 % sans dommage (Floride). Conséquences ici : la couche télécoms est
  cherchée jusqu'à 40 km autour de la zone (environ 3 000 stations pour le quartier
  CHUV, dont 271 dans le quartier), chaque établissement de santé reçoit environ
  3 000 liens, et il ne perd le réseau qu'en cas de panne de toutes ces stations.
  À tester en sensibilité (Table C.8 de [M23] ne fait pas varier ce seuil).
  **Désactivée par défaut** (`enabled: false`, choix du 9 déc. 2026) tant qu'aucune
  valeur suisse n'est publiée ; activable pour le test de sensibilité. Désactivée, elle
  ne fixe plus la marge de recherche : seules les stations de la zone sont lues.
  Pompiers, police et ambulances : pas dans la table de [M23], donc pas de règle.
- Sites de la marge (`hors_zone`) : ils servent seulement de sources. Leurs propres
  sources ne sont pas cherchées (les postes ne sont connus que jusqu'à D_max autour de
  la zone), ils ne sont donc la cible d'aucun lien.
- Exception de puissance (un poste saturé fait raccorder le site à un poste plus
  éloigné) : non modélisée, la capacité et la charge des postes ne sont pas publiques.
- La proximité ne dit pas quel poste dessert vraiment un bâtiment : le réseau de
  distribution n'est pas public.
- Accès à l'hôpital par la route (`population-depend-hopital-route`) : [M23]
  Table C.3, dépendance 9 « health → people » : pas de redondance, accès routier,
  seuil 100 000 m. Annexe C.1.3 : 100 km = « a travel time of little more than the
  "golden hour" crucial in medical emergencies, when considering average travel
  speeds on a highway ». Le même texte dit « Healthcare can be provided from any
  reachable healthcare facility », ce qui contredit la table ; on suit la table
  (l'hôpital le plus proche par la route). Seuls les hôpitaux : leur couche « health »
  est une liste d'hôpitaux ([M23] Table C.1). La règle attend la couche population
  et reste ignorée sans elle. Les seuils de [M23] ont été réglés pour la Floride
  (accès > 99 % à l'état de base) : à Lausanne, 100 km revient à « l'hôpital le plus
  proche par la route ».
- Les routes ne tombent pas en panne dans le moteur : une route coupée ne retire
  pas encore le lien (étape 9 de l'annexe A de [M23]).
- Aucune infrastructure ne dépend des routes dans [M23] Table C.3 : la règle
  « réparation des postes ← routes » (`reparation-poste-depend-routes`) reste
  désactivée.

## Comparaison avec des pannes réelles

Test du 11 déc. 2026 de la règle « poste > 36 kV le plus proche » sur 4 pannes de
postes haute tension de Lausanne, connues par la presse et la Ville (sources
relevées, à relire avant citation : communiqués lausanne.ch, 24 heures, RTS,
swissinfo). Données : postes OFEN > 36 kV, bâtiments du registre des adresses de
swisstopo (un EGID = un bâtiment), STATPOP 2025 par hectare (OFS). On met le poste en
panne et on compare la zone prédite aux quartiers cités.

| Panne | Quartiers cités retrouvés | Ampleur prédite / réelle | Verdict |
|---|---|---|---|
| 11 août 2020, Bellefontaine | tous (gare, Sous-Gare, Ouchy, centre) | ≈ ×2,3 à ×4 | bonne zone, trop grande |
| 16 sept. 2018, Praz-Séchaud | communes oui (Pully, Belmont, Epalinges) ; Bellevaux, Vennes, Chailly non | ≈ ×1,7 | à moitié |
| 22 févr. 2010, Romanel puis Sébeillon | Le Mont, Romanel, Jouxtens seulement | ≈ 6 fois trop petit (≈ 70 % de l'agglomération en réalité) | raté |
| 12 avr. 2012, Banlieue-Ouest | aucun (Romanel, Jouxtens, Le Mont, Lausanne Nord) | — | raté |

Le réseau de postes reconstruit par les lignes OFEN (connexité vers les lignes qui
sortent de la zone) ne fait pas passer 2010 ni 2012 : le réseau est maillé, si
Romanel tombe Banlieue-Ouest reprend. En 2010, la panne s'est propagée par
surcharge (Romanel lâche, puis Sébeillon explose) : il faudrait les capacités des
postes et un calcul de flux comme [M23], données non publiques. Les durées réelles
(20 min à ≈ 7 h 40) dépassent 3 fois sur 4 le CAIDI de l'ElCom (≈ 56 min).
