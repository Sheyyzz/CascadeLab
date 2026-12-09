# Sources de données par couche

Une fiche par couche : qui publie, sous quelle licence, dans quel format, à quel
rythme, et ce que la donnée **ne dit pas**. Règle du projet : on n'utilise une
valeur que si sa source est citée ici ou dans [liens-automatiques.md](liens-automatiques.md)
/ [moteur.md](moteur.md). Le reste est une hypothèse marquée comme telle, ou n'est pas utilisé.

Chaque nœud garde son origine dans `Node.source` (plugin qui l'a produit). Les
**liens** entre sites ne viennent d'aucune de ces sources : ils sont estimés par
règle ([liens-automatiques.md](liens-automatiques.md)), car les réseaux de
distribution (moyenne et basse tension, conduites d'eau) ne sont pas publics.

Légende de l'état :

- **utilisée** : branchée dans le pipeline ;
- **vérifiée** : fiche officielle lue, pas encore branchée ;
- **à vérifier** : piste non confirmée, ne pas utiliser en l'état.

Dernière vérification : 9 décembre 2026.

## Énergie

| Source | État | Éditeur | Licence | Accès | Mise à jour |
|---|---|---|---|---|---|
| OpenStreetMap `power=substation` | utilisée (`osm`) | contributeurs OSM | ODbL 1.0, mention « © les contributeurs d'OpenStreetMap » | API Overpass | continue |
| Installations électriques d'une tension nominale supérieure à 36 kV | utilisée (`ofen`) | OFEN et exploitants des installations | utilisation libre, citation de la source obligatoire ([conditions opendata.swiss](https://opendata.swiss/fr/terms-of-use#terms_by)) | [GeoPackage](https://geodienste.ch/downloads/elektrische_anlagen_ueber_36kv?data_format=gpkg), [WFS](https://geodienste.ch/db/elektrische_anlagen_ueber_36kv_v1_0_0/deu) | mensuelle |

Contenu de la couche OFEN, d'après sa [fiche opendata.swiss](https://opendata.swiss/en/dataset/elektrische-anlagen-mit-einer-nennspannung-von-uber-36-kv/resource/292702fa-7f76-4c76-8a50-79d47289efcc) :
lignes, sous-stations et stations de transformation au-dessus de 36 kV.

Limites :

- **Incomplète** : « certains exploitants n'ont pas encore livré leurs données »
  (fiche opendata.swiss). Un poste absent de la couche OFEN n'est donc pas un poste
  inexistant : on garde les postes OSM en complément, marqués comme tels.
- Rien sous 36 kV : les postes de quartier et le raccordement des bâtiments ne sont
  pas publics. Le lien poste → site reste estimé.
- Les postes (`station_point`, 893 en décembre 2026) n'ont **pas d'attribut de
  tension** : seulement nom (`designation`), propriétaire, type (`type_de_station`)
  et précision de la position (`determination_planimetrique` : `precise` ou
  `imprecise`, gardée dans `precision_position`). Seules les lignes
  (`ligne_electrique`) portent une tension. Le nœud reçoit `tension: "> 36 kV"`,
  qui est le périmètre du jeu, pas une mesure.
- Types de postes (`type_de_station`, décembre 2026) : `sousStation` 606,
  `stationTransformatrice` 273, `stationAeroSouterraine` 7, `centraleElectrique` 5,
  `stationDeCouplage` 2. Seuls les deux premiers deviennent des postes (`substation`).
- 192 des 606 sous-stations ont une position `imprecise`.
- Les 18 sous-stations des SI Lausanne n'ont pas de nom (`designation` vide).
- Le contour du poste (`station_surface`) manque pour une partie des postes.
- Le nom du modèle de géodonnées (MGDM) n'est pas indiqué sur la fiche ; on ne le cite pas.

Lecture dans le pipeline (`cascadelab/pipeline/sources/ofen.py`) :

- Le GeoPackage est lu avec SQLite seul (norme OGC GeoPackage, `cascadelab/core/gpkg.py`).
- Coordonnées MN95 (EPSG:2056) converties en WGS84 avec les formules approchées de
  swisstopo ([document](https://www.swisstopo.admin.ch/dam/fr/sd-web/KLRCX9XIdXDu/ch1903wgs84-FR.pdf),
  précision de l'ordre du mètre). Testé sur l'exemple de contrôle du document.
- Le jeu est national : téléchargé une fois dans `data/raw/_commun/ofen/`, puis
  découpé autour de la zone. Rien n'est propre à Lausanne.
- **Même poste dans OFEN et OSM** : les noms diffèrent, donc un nœud OSM est
  reconnu comme le même poste quand sa position tombe dans le contour officiel du
  poste (test du point dans le polygone, Shimrat 1962). On garde le nœud OFEN.
  Sans contour publié, les deux nœuds restent : `cascadelab fetch` affiche combien
  de postes OFEN sont dans ce cas. Aucun seuil de distance n'est inventé pour combler ce manque.
- Les postes OSM non rapprochés restent dans le graphe (source `osm`) : ce sont
  surtout des postes de quartier, sous 36 kV, que le jeu OFEN ne couvre pas.

## Santé et secours

| Source | État | Éditeur | Licence | Accès | Mise à jour |
|---|---|---|---|---|---|
| OpenStreetMap `amenity=hospital`, `amenity=clinic`, `amenity=fire_station`, `amenity=police`, `emergency=ambulance_station` | utilisée (`osm`) | contributeurs OSM | ODbL 1.0 | API Overpass | continue |
| Typologie des hôpitaux (K111 … K235) | vérifiée | **OFS** (pas l'OFSP), version 5.2, 2006 | à vérifier | [document technique](https://www4.ti.ch/fileadmin/DSS/DSP/StatsSanitarie/2_Statistica_ospedaliera_federale/5_Documentazione_tecnica_completa/Tipologia_UST_degli_ospedali.pdf) | — |

La typologie OFS classe les établissements selon leur activité : K111 = hôpitaux
universitaires, K112 = prise en charge centralisée niveau 2, K121 à K123 = soins de
base, K2x = cliniques spécialisées (psychiatrie, réadaptation, chirurgie…). Elle
sert à distinguer les soins aigus des cliniques. Elle **ne dit rien** sur la double
alimentation électrique ni sur les groupes électrogènes : on ne peut pas en déduire
la redondance d'un site.

## Télécommunications

| Source | État | Éditeur | Licence | Accès | Mise à jour |
|---|---|---|---|---|---|
| Stations de téléphonie mobile | vérifiée | OFCOM | utilisation libre, citation obligatoire | [fiche](https://ckan.opendata.swiss/fr/dataset/mobilfunkanlagen) : WMS/WMTS, API REST geo.admin.ch | annuelle |

Limites : attributs (puissance, technologie, opérateur) et précision des positions
non confirmés sur la fiche. Aucune source publiée trouvée pour l'autonomie des
batteries des antennes : pas de délai dans le moteur.

## Eau

| Source | État | Éditeur | Licence | Accès |
|---|---|---|---|---|
| OpenStreetMap `man_made=pumping_station`, `water_works`, `wastewater_plant`, `reservoir_covered`, `water_tower` | prévue (étape 2, déjà dans `config/osm_tags.yaml`) | contributeurs OSM | ODbL 1.0 | API Overpass |
| Stations d'épuration (OFEV, canton de Vaud) | à vérifier | — | — | — |

Le réseau de conduites n'est pas public (cadastre non réutilisable) : les liens
réservoir → quartier restent estimés.

## Transports

| Source | État | Éditeur | Licence | Accès |
|---|---|---|---|---|
| Horaires GTFS (métro m1/m2, bus TL) | à vérifier | opentransportdata.swiss | à vérifier | GTFS |
| OpenStreetMap `power=substation` + `substation=traction` | à vérifier | contributeurs OSM | ODbL 1.0 | API Overpass |

Aucune source trouvée pour l'alimentation des sous-stations de traction du métro
(simple ou double) : pas de règle N-1 dédiée.

## Paramètres temporels

| Valeur | Source | Usage possible |
|---|---|---|
| SAIDI non planifié 2024 : 10 min par client et par an ; SAIFI : 0,18 coupure par client et par an (coupures de 3 min ou plus) | ElCom, [Qualité de l'approvisionnement en électricité 2024](https://www.elcom.admin.ch/dam/fr/sd-web/t9b4bwV7G7NG/322-000001_BE_Stromversorgungsqualitat_2024_f.pdf) | durée moyenne d'une coupure CAIDI = SAIDI / SAIFI ≈ 55 min. Moyenne suisse, pas lausannoise : c'est une **durée de réparation**, pas un délai de propagation |
| Classes de basculement de l'alimentation de sécurité des locaux médicaux | IEC 60364-7-710 (NIBT partie 7.10) | texte payant : valeurs à lire dans la norme avant tout usage |

Valeurs **non sourcées**, à ne pas utiliser : autonomie des groupes électrogènes de
24 à 72 h, batteries d'antennes de 30 min à 2 h, délais « t₀ + 2 h » pour les
antennes et « t₀ + 48 h » pour les hôpitaux, double alimentation des sous-stations
du métro, « règle radiale » sous 36 kV.

## Publication

Règle du plan : on ne publie pas de carte des points faibles. La démo publique
utilise des positions floutées (`publication.blur_m` dans `config/defaults.yaml`).
