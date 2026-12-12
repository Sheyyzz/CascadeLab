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

Dernière vérification : 9 décembre 2026 (swissNAMES3D : 11 décembre 2026).

## Noms et codes des sites

| Source | État | Éditeur | Licence | Accès | Mise à jour |
|---|---|---|---|---|---|
| swissNAMES3D, noms de lieux habités (`Quartierteil`, `Quartier`, `Ortsteil`, `Ort`) | utilisée en Suisse (`noms: swissnames3d`, nom « Type — Quartier » et code `TYP-QUA-NN` des sites sans nom) | Office fédéral de topographie swisstopo | OGD swisstopo : utilisation libre, citation de la source obligatoire (« Office fédéral de topographie swisstopo », [conditions](https://www.swisstopo.admin.ch/fr/conditions-dutilisation-geodonnees-et-geoservices-gratuits)) | [CSV zippé LV95, STAC](https://data.geo.admin.ch/api/stac/v0.9/collections/ch.swisstopo.swissnames3d) | annuelle (jeu du 29 avril 2026) |
| OpenStreetMap `boundary=administrative` (niveau commune) | utilisée (commune de chaque site) | contributeurs OSM | ODbL 1.0, mention « © les contributeurs d'OpenStreetMap » | API Overpass | continue |
| OpenStreetMap `place=suburb`, `quarter` | utilisée hors de Suisse (`noms: osm`) et en repli si swissNAMES3D manque | contributeurs OSM | ODbL 1.0 | API Overpass | continue |

**swissNAMES3D (Suisse)** : on lit le fichier de points (classe
`TLM_SIEDLUNGSNAME_ZENTRUM`, un point par nom). Le site prend, dans sa commune, le point
le plus proche parmi les sous-quartiers (`Quartierteil`), quartiers (`Quartier`) et
parties de localité (`Ortsteil`), sans seuil, comme « le poste le plus proche » pour les
liens ; sans aucun de ces noms dans la commune, la localité (`Ort`) la plus proche.
Les trois niveaux ne sont pas classés entre eux : les points n'ont pas de rayon, et un
classement « le plus fin d'abord » faisait gagner un sous-quartier lointain sur un
quartier tout proche (Berne, jeu 2026 : presque tout est `Quartier`, et les postes du
Wyler prenaient « Waldau », seul `Quartierteil` de la commune, à 2,4 km, au lieu de
« Wylerholz » à 150 m). Le centre de Lausanne compte 16 quartiers et 106 sous-quartiers
(Béthusy, La Sallaz, Chailly, Hôpitaux…). Montreux a surtout des sous-quartiers
(Basset, Jaman…) et des localités (`Ort` : Clarens, Territet, Chernex) ; un site de
Clarens prend donc en général le nom d'un sous-quartier voisin. Archive téléchargée une
fois dans `data/raw/_commun/swissnames3d/`.

**Noms OSM génériques** : un `name` OSM qui ne dit que le type (« Umspannwerk »,
« Sous-station », « Polizia ») est ignoré, et le site est nommé comme un site sans nom ;
le nom d'origine reste dans `nom_osm` (infobulle de la carte). Règle de l'éditeur iD
(validation « suspicious_name ») : nom égal à la clé ou à la valeur du tag, au nom ou à un
alias du type d'objet ([id-tagging-schema](https://github.com/openstreetmap/id-tagging-schema)
7.4.0, ISC), ou à un motif générique de la
[name-suggestion-index](https://github.com/osmlab/name-suggestion-index) (BSD-3-Clause) ;
un site avec `wikidata` garde son nom. Seul écart : iD ne compare qu'à la langue de
l'utilisateur, ici à l'anglais et aux langues nationales. Liste relevée le 11 déc. 2026 :
`config/noms_generiques.json`. Non couverts, faute de source : « Unterwerk », « Poste
électrique », « Cabina », « Trafostation », « Spital ».

**OSM (partout, et repli)** : comme dans l'adresse de Nominatim (page « Place Ranking »),
chaque partie doit contenir le site : d'abord la commune dont le contour officiel contient le site, puis le quartier
le plus fin de cette commune qui le couvre (contour s'il est dessiné en surface, sinon
cercle de la table « extent » : 2 km pour `suburb`, 1 km pour `quarter`). Sans quartier,
le nom de la commune. Rien n'est propre à Lausanne : la même requête marche ailleurs.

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
- Postes de traction : le GeoPackage n'a pas de champ « réseau » pour les postes. La
  même couche sur geo.admin (`ch.bfe.elektrische-anlagen_ueber_36`, API `find`,
  décembre 2026) en a un, `stromnetztyp` : ses 111 postes « Bahnstrom » (courant de
  traction 16,7 Hz) ont tous le propriétaire `SBB`, et aucun poste `SBB` n'est en
  « Allgemeinstrom » (réseau public 50 Hz). Les postes dont le `proprietaire` est
  `SBB` reçoivent donc `reseau: traction` : gardés dans le graphe (futurs liens avec
  les gares), exclus des règles des sites civils. Côté OSM : `substation=traction`, ou
  `frequency` renseigné sans 50.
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
- **Même poste dans OFEN et OSM** : les noms diffèrent, donc on compare les
  géométries (test du point dans le polygone, Shimrat 1962), dans les deux sens :
  le nœud OSM tombe dans le contour officiel du poste (`station_surface`), ou le
  point officiel (`station_point`) tombe dans le contour OSM du poste (surface
  `power=substation`, demandée à Overpass avec `out geom`). On garde le nœud OFEN.
  Sans contour d'aucun côté, les deux nœuds restent : `cascadelab fetch` affiche
  combien de postes sont rapprochés et par quel contour. Aucun seuil de distance n'est
  inventé pour combler ce manque.
- **Poste OSM au bout d'une ligne OFEN** : certains postes manquent dans
  `station_point` alors que leurs lignes y sont. Exemple vérifié le 12 déc. 2026 sur
  geo.admin (`ch.bfe.elektrische-anlagen_ueber_36`) : l'UW Herti (Zoug) n'a aucun
  poste OFEN à moins de 1,5 km, mais les câbles 110 kV « L0163/L0164 Altgass – Herti
  A/B » (Axpo) y aboutissent. Un poste OSM dont le contour contient l'extrémité d'une
  ligne `ligne_electrique` reçoit donc `tension: "> 36 kV"`, `tension_origine:
  ligne_ofen` et la tension de la ligne dans `tension_ofen` (fiche : « 110 kV (ligne
  OFEN raccordée) »). Règle publiée : « Line endpoints that fall within a substation
  footprint are assigned to that substation » (Britto et al. 2026, *Building Power
  Grid Models from Open Data*, [arXiv:2605.04289](https://arxiv.org/abs/2605.04289),
  § 3.3.9). Les auteurs élargissent les contours de ≈ 66 m ; on garde le contour tel
  quel. Lignes des CFF (`SBB`) ignorées. Limite : la forme de la valeur `tension` des
  lignes dans le GeoPackage n'a pas été vérifiée depuis le cloud (geo.admin écrit
  « S110kV ») ; une valeur illisible laisse « > 36 kV » sans tension exacte.
- Les postes OSM non rapprochés restent dans le graphe (source `osm`) : ce sont
  surtout des postes de quartier, sous 36 kV, que le jeu OFEN ne couvre pas.

## Santé et secours

| Source | État | Éditeur | Licence | Accès | Mise à jour |
|---|---|---|---|---|---|
| OpenStreetMap `amenity=hospital`, `amenity=clinic`, `amenity=fire_station`, `amenity=police`, `emergency=ambulance_station` | utilisée (`osm`) | contributeurs OSM | ODbL 1.0 | API Overpass | continue |
| Typologie des hôpitaux (K111 … K235) | vérifiée | **OFS** (pas l'OFSP), version 5.2, 2006 | à vérifier | [document technique](https://www4.ti.ch/fileadmin/DSS/DSP/StatsSanitarie/2_Statistica_ospedaliera_federale/5_Documentazione_tecnica_completa/Tipologia_UST_degli_ospedali.pdf) | — |
| Chiffres-clés des hôpitaux suisses (liste des établissements et de leurs sites) | utilisée (`ofsp`, vérification des hôpitaux OSM) | OFSP, d'après la statistique des hôpitaux de l'OFS | « BY-ASK » ([conditions opendata.swiss](https://opendata.swiss/fr/terms-of-use#terms_by_ask)) : usage non commercial libre avec la source, usage commercial sur autorisation ; le fichier dit « Reproduction partielle autorisée avec la mention de la source » | XLSX, un jeu par année sur opendata.swiss (ex. [2024](https://opendata.swiss/fr/dataset/kennzahlen-der-schweizer-spitaler-2024)) | annuelle (données 2024 publiées le 12 mai 2026) |
| Répertoire officiel des adresses de bâtiments | utilisée (géocodage des sites OFSP) | swisstopo (mensuration officielle, RegBL de l'OFS) | libre avec mention de la source (geo.admin.ch) | [service de recherche](https://api3.geo.admin.ch/rest/services/api/SearchServer) de geo.admin.ch, origine `address` | continue |

La typologie OFS classe les établissements selon leur activité : K111 = hôpitaux
universitaires, K112 = prise en charge centralisée niveau 2, K121 à K123 = soins de
base, K2x = cliniques spécialisées (psychiatrie, réadaptation, chirurgie…). Elle
sert à distinguer les soins aigus des cliniques. Elle **ne dit rien** sur la double
alimentation électrique ni sur les groupes électrogènes : on ne peut pas en déduire
la redondance d'un site.

### Vérification des hôpitaux OSM (liste OFSP)

Dans OSM, n'importe qui peut taguer un cabinet `amenity=hospital` (ex. « Osteo 7/7 »
à Lausanne). Or les hôpitaux et les cliniques n'ont pas la même règle de liens
([liens-automatiques.md](liens-automatiques.md)). Chaque « hôpital » OSM est donc
comparé à la liste de l'OFSP (`cascadelab/pipeline/clean/verif_hopitaux.py`) :

- il **reste un hôpital** s'il correspond à un site d'un établissement de type
  K1xx (hôpital de soins généraux, typologie OFS version 5.3, 2022, colonne `Typ`) ;
- il **devient une clinique** s'il correspond à un établissement de type K2xx
  (clinique psychiatrique, de réadaptation ou spécialisée), ou s'il n'est pas dans
  la liste. Règle stricte choisie le 9 décembre 2026.

Un site OSM et un site OFSP sont le même site, sans seuil de distance, si :

1. l'adresse OSM (`addr:street`, `addr:housenumber`, `addr:city`) est identique à
   celle du site OFSP, ou
2. l'adresse OFSP, placée par le répertoire officiel des adresses de swisstopo,
   tombe dans la surface OSM de l'hôpital (point dans le polygone, Shimrat 1962,
   comme pour les postes OFEN). La requête Overpass demande ce contour pour les
   types listés dans `outline_kinds` (`config/osm_tags.yaml`).

« Identique » veut dire : mêmes rue, numéro et localité, en ignorant majuscules,
accents, apostrophes et tirets. Le NPA n'est pas comparé, car une grande institution
peut avoir son propre NPA postal : l'OFSP donne « Rue du Bugnon 21, 1011 Lausanne »
pour le CHUV, alors que le répertoire officiel place ce bâtiment au NPA 1005. La
réponse du service de swisstopo n'est gardée que si son adresse est identique à
celle demandée : sa recherche est approchée (pour « Bugnon 21, 1011 » elle propose
d'abord « Bugnon 25 »).

La raison est écrite dans le nœud (`ofsp_statut`, `ofsp_raison`, `ofsp_type`,
`ofsp_etablissement`, `osm_kind`) et affichée dans la fiche de la carte.

Contenu du fichier OFSP : environ 270 établissements, une feuille par
établissement (adresse, type OFS, lits, journées de soins) et une feuille par site
géographique (nom, adresse, prestations, sans coordonnées). On prend le jeu **le
plus récent qui publie les journées de soins**, trouvé par l'API d'opendata.swiss :
aucune année n'est codée en dur. L'édition 2024 (publiée le 12 mai 2026) ne les
publie pas : « à l'exception du chiffre-clé PflegetageT » (description des
chiffres-clés 2024, p. 3, passage au relevé SpiGes de l'OFS). On prend donc
l'édition 2023 (publiée le 5 mars 2025) pour tout : liste, lits et journées, pour
que les chiffres viennent de la même année. Un ancien téléchargement sans journées
est remplacé au prochain `cascadelab fetch`. Le fichier est gardé dans
`data/raw/_commun/ofsp/`, les adresses géocodées dans `data/raw/_commun/adresses/`.

### Lits et patients hospitalisés (liste OFSP)

Chaque hôpital ou clinique reconnu dans la liste porte, dans sa fiche, les lits et
le nombre moyen de patients présents de son établissement
(`cascadelab/pipeline/sources/ofsp.py`) :

- **lits** : somme de `BettenStatA/P/R/B` (soins aigus, psychiatrie, réadaptation,
  maisons de naissance), « moyenne des lits à disposition pour l'exploitation » ;
- **patients présents en moyenne** = journées de soins ÷ jours de l'année (366 en
  2024, 365 sinon). C'est le calcul de l'OFSP lui-même pour les lits (« journées-lits
  d'exploitation divisé par le nombre de jours dans l'année », description 2024,
  `BettenStat`) et le taux d'occupation (journées ÷ journées-lits). Journées de
  soins = `PtageStatMST` (2023) ou `PflegetageT` (2024) : traitement hospitalier,
  sans jour de sortie, tous types d'activité, sans les traitements de longue durée.

Une ligne du fichier est un **établissement** (une entité juridique), parfois
réparti sur plusieurs sites (`AnzStand`). L'OFSP ne publie pas les lits ni les
journées par site, seulement si chaque site hospitalise (`LA_Standort` : « Stat »)
ou non (« Amb »). Aucune répartition entre sites (choix du 12 décembre 2026) :

| Site reconnu | Chiffre affiché | Dans la simulation |
|---|---|---|
| seul site « Stat » de son établissement (ou établissement sans liste de sites) | tous les patients de l'établissement | exact |
| site publié « Amb » seulement | 0 | exact |
| un des sites « Stat » d'un établissement qui en a plusieurs (ex. CHUV : Bugnon 21, Yverdon, Prangins) | « au plus » le total de l'établissement | à part, « au plus » |

Édition 2023 : 186 établissements sur un seul site, 90 sur plusieurs, dont 31 avec
un seul site « Stat ». Le CHUV (1 300 lits, 420 895 journées, environ 1 153 patients
par jour) hospitalise sur 3 sites : son chiffre est un majorant pour le Bugnon.

Patients hospitalisés touchés (`cascadelab/engine/patients.py`), à part des
habitants : E[N] = Σ p_s · n_s, comme pour les habitants. Un même site OFSP reconnu
dans plusieurs bâtiments OSM compte une fois ; le total d'un établissement
« au plus » compte une fois, avec la plus grande probabilité de panne de ses sites.
Les règles de liens restent celles de Mühlhofer (poste → habitants, hôpital →
habitants) : les patients ne sont pas des nœuds du graphe, seulement un chiffre porté
par l'hôpital.

Limites :

- **Liste des sites incomplète** pour les grands établissements : le CHUV n'a que
  3 sites (Bugnon 21 à Lausanne, psychiatrie à Yverdon et à Prangins). Un bâtiment
  du CHUV tagué hôpital dans OSM mais hors du contour qui contient le Bugnon 21
  (ex. un hôpital à une autre adresse) devient une clinique. Choix assumé : la règle
  ne repose que sur la source officielle.
- Dans la feuille des sites, les lettres accentuées sont remplacées par « ? »
  (ex. « H?pital ») : ce caractère accepte n'importe quelle lettre à la comparaison.
- Certaines adresses OFSP ne sont pas retrouvées dans le répertoire officiel
  (13 sur 48 dans le canton de Vaud en décembre 2026) : abréviations (« Rte »),
  rue sans numéro (« Route de Valmont »), nom différent (« Avenue Vinet » pour
  l'avenue Alexandre-Vinet), localité qui n'est pas la commune (Clarens). Ces sites
  ne sont reconnus que si OSM porte exactement la même adresse.
- Seuls les hôpitaux OSM sont vérifiés : un vrai hôpital tagué `amenity=clinic`
  dans OSM reste une clinique.
- Sans réseau, ou sans fichier OFSP, les hôpitaux ne sont pas vérifiés et
  `cascadelab fetch` le signale.
- Lits et patients sont des moyennes annuelles de l'année du fichier (2023), pas
  l'occupation du jour de la panne. Un site non reconnu dans la liste n'a pas de
  chiffre.
- Licence BY-ASK : citer « OFSP, Chiffres-clés des hôpitaux suisses 2023 ». Un usage
  commercial demande l'autorisation de l'OFSP.

## Eau

| Source | État | Éditeur | Licence | Accès | Mise à jour |
|---|---|---|---|---|---|
| OpenStreetMap `man_made=pumping_station`, `man_made=water_works`, `man_made=wastewater_plant`, `man_made=reservoir_covered`, `man_made=water_tower` | utilisée (`osm`) | contributeurs OSM | ODbL 1.0, mention « © les contributeurs d'OpenStreetMap » | API Overpass | continue |

Types de sites (`config/osm_tags.yaml`) : `water_pumping` (stations de pompage),
`water_treatment` (traitement de l'eau potable et stations d'épuration),
`water_reservoir` (réservoirs couverts, châteaux d'eau).

Limites :

- Le réseau de conduites n'est pas public (cadastre des conduites non réutilisable) :
  on ne sait pas quel réservoir dessert quel quartier, ni quelle station remplit
  quel réservoir. Aucun lien eau → eau n'est donc créé.
- Une station de pompage OSM peut pomper de l'eau potable ou des eaux usées. OSM le
  précise avec `substance` (ou l'ancien `pumping_station`), gardé dans le nœud quand
  il est renseigné ([wiki OSM](https://wiki.openstreetmap.org/wiki/Tag:man_made=pumping_station)).
  Les deux types dépendent de l'électricité ; ils restent dans le même type de site.
- Couverture OSM inégale : des stations peuvent manquer ou être mal placées.
- Lien avec l'électricité : voir `pompage-depend-poste-proche` dans
  [liens-automatiques.md](liens-automatiques.md). Aucune autonomie publiée
  (groupes de secours, réserves des réservoirs) : pas de délai dans le moteur.

## Télécommunications

| Source | État | Éditeur | Licence | Accès | Mise à jour |
|---|---|---|---|---|---|
| Stations de téléphonie mobile | utilisée (`ofcom`) | OFCOM | « utilisation libre » sur [opendata.swiss](https://opendata.swiss/fr/dataset/mobilfunkanlagen), « citation de la source obligatoire » dans le catalogue de geo.admin.ch : on cite l'OFCOM | [fichier national GeoJSON](https://data.geo.admin.ch/browser/index.html#/collections/ch.bakom.standorte-mobilfunkanlagen) (service STAC de geo.admin.ch, MN95) | annuelle sur la fiche ; fichier daté du 8 déc. 2026 |

Contenu, d'après les [explications de l'OFCOM](https://www.bakom.admin.ch/fr/explications-concernant-la-carte-synoptique)
(22 853 stations en décembre 2026) :

- `station` : « indication de l'opérateur et du nom de la station » (ex. « Swisscom
  LSRS »). Le premier mot donne `operateur` : Swisscom, Salt, Sunrise, SBB.
- `typ_fr` → `type_station` : « Outdoor > 6 Werp », « Outdoor ≤ 6 Werp », « Indoor ≤ 6
  Werp », « Tunnel », « Station temporaire » (Werp = puissance rayonnée en watts).
- `power_fr` → `puissance` : classe de puissance ERP90, très faible (jusqu'à 6 W),
  faible (jusqu'à 500 W), moyenne (jusqu'à 5 000 W), forte (plus de 5 000 W).
- `techno_fr` → `technologies` : 2G à 5G.

Lecture dans le pipeline (`cascadelab/pipeline/sources/ofcom.py`) : le fichier est
national, téléchargé une fois dans `data/raw/_commun/ofcom/`, puis découpé autour de la
zone, comme la couche OFEN. La documentation de geo.admin.ch demande de passer par ce
fichier : l'API `identify` rend 200 objets au plus par requête, et l'interroger morceau
par morceau pour exporter une couche est interdit. Le fichier n'a pas d'identifiant :
un nœud est nommé par sa station et sa position MN95 (uniques ensemble).

Limites :

- **Position** : « position du premier mât d'une station ». Une station peut avoir
  d'autres mâts (même toit ou toit voisin) qui ne sont pas dans le fichier.
- Les stations de moins de 1 W ne sont pas dans le fichier.
- Rien sur l'alimentation électrique des stations ni sur leurs batteries : le lien
  station → poste est estimé ([liens-automatiques.md](liens-automatiques.md)), et
  aucune source publiée ne donne l'autonomie des batteries, donc pas de délai dans le moteur.
- Rien sur le réseau fixe (centraux, fibre) : non public.

## Eau

| Source | État | Éditeur | Licence | Accès |
|---|---|---|---|---|
| OpenStreetMap `man_made=pumping_station`, `water_works`, `wastewater_plant`, `reservoir_covered`, `water_tower` | prévue (étape 2, déjà dans `config/osm_tags.yaml`) | contributeurs OSM | ODbL 1.0 | API Overpass |
| Stations d'épuration (OFEV, canton de Vaud) | à vérifier | — | — | — |

Le réseau de conduites n'est pas public (cadastre non réutilisable) : les liens
réservoir → quartier restent estimés.

## Transports

| Source | État | Éditeur | Licence | Accès | Mise à jour |
|---|---|---|---|---|---|
| OpenStreetMap `highway=motorway`, `motorway_link`, `trunk`, `trunk_link`, `primary`, `primary_link` | utilisée (`routes`, distance par la route) | contributeurs OSM | ODbL 1.0, mention « © les contributeurs d'OpenStreetMap » | API Overpass | continue |
| Horaire officiel, jeu « Timetable <année> (GTFS2020) » | utilisée (`gtfs`) | opentransportdata.swiss | utilisation libre, citation de la source obligatoire ([conditions opendata.swiss](https://opendata.swiss/fr/terms-of-use#terms_by)) | [fiche](https://ckan.opendata.swiss/dataset/fahrplan-2026-gtfs2020), fichier zip national (≈ 290 Mo, 4,6 Go décompressé) | deux fois par semaine |
| OpenStreetMap `power=substation` + `substation=traction` | à vérifier | contributeurs OSM | ODbL 1.0 | API Overpass | continue |

Routes (`cascadelab/pipeline/sources/routes.py`) :

- Ce ne sont pas des sites : elles ne servent qu'à mesurer la distance par la route
  des règles `link_condition: distance_route`. Elles sont téléchargées par
  `cascadelab fetch` seulement si une règle active en a besoin, jusqu'à D_max
  autour de la zone (`data/raw/<ville>/<zone>/routes/routes.json`).
- Classes retenues : celles de Mühlhofer et al. 2023, Table C.1 (autoroutes, routes
  principales et leurs bretelles), dans `config/osm_tags.yaml` (`routes_highway`).
  En ville, ce réseau est peu dense : un site est rattaché au carrefour de ce réseau
  le plus proche, qui peut être à plusieurs centaines de mètres.
- Pas de nettoyage (fusion de lignes, ronds-points, liaison des morceaux isolés,
  faits par les auteurs) : un site rattaché à un morceau isolé n'atteint rien et
  reste sans lien (`cascadelab liens` le liste).
- Sens uniques ignorés : les routes se parcourent dans les deux sens.

Arrêts (`cascadelab/pipeline/sources/gtfs.py`) :

- Le fichier est national : téléchargé une fois dans `data/raw/_commun/gtfs/`, puis
  découpé autour de la zone. Le jeu le plus récent est pris (horaire de l'année
  suivante s'il est publié, sinon de l'année en cours).
- Un nœud par gare ou arrêt : les quais sont regroupés sous leur `parent_station`
  ([référence GTFS](https://gtfs.org/documentation/schedule/reference/)), à la
  position de la gare.
- Type de site d'après le type de ligne (`route_type`) qui dessert l'arrêt, pas
  d'après le nom des lignes : `metro_station` (1, 400–404), `tram_stop` (0,
  900–906). Valeurs de base GTFS et « Extended GTFS Route Types » (Google), que le
  jeu suisse utilise. Un arrêt desservi par plusieurs types prend le premier de
  cette liste. Bus, trains, bateaux et funiculaires ne sont pas retenus (les bus
  retirés le 9 déc. 2026 : aucune règle ne les utilise ; codes 3 et 700–716 pour
  les remettre). L'attribut `lignes` liste les lignes qui desservent l'arrêt.
- Lecture d'environ 1 min et demie (`stop_times.txt` fait 3,7 Go), à chaque
  `cascadelab fetch`.
- Pas de tram à Lausanne dans l'horaire 2026 : il apparaîtra tout seul quand il
  sera dans le GTFS.
- Aucun lien vers l'électricité : aucune source trouvée pour l'alimentation des
  sous-stations de traction du métro (simple ou double), ni de règle de transport
  public dans Mühlhofer et al. 2023, Table C.3.

## Population

| Source | État | Éditeur | Licence | Accès | Mise à jour |
|---|---|---|---|---|---|
| Statistique de la population et des ménages (STATPOP) : habitants par hectare | utilisée (`ofs`) | OFS | opendata.swiss : « usage libre » ([fiche](https://opendata.swiss/fr/dataset/bevolkerungsstatistik-einwohner), [conditions](https://opendata.swiss/fr/terms-of-use#terms_open)) ; la métainformation de l'OFS indique OPEN-BY-ASK. Source à citer : OFS | couche `ch.bfs.volkszaehlung-bevoelkerungsstatistik_einwohner`, [API geo.admin.ch](https://api3.geo.admin.ch/rest/services/api/MapServer/ch.bfs.volkszaehlung-bevoelkerungsstatistik_einwohner) (`identify`) | annuelle (dernière année : 2025) |

- Grille de 100 m × 100 m. Chaque case est identifiée par son RELI : coin sud-ouest
  en hectomètres (4 chiffres E, 4 chiffres N, en MN03).
- Protection des données : l'OFS publie les cases de 1 à 3 habitants avec la valeur
  « 3 » (aucune case à 1 ou 2 n'apparaît sur Lausanne, vérifié le 9 déc. 2026). Le
  nombre de personnes touchées est donc donné en fourchette
  (`cascadelab/engine/personnes.py`).
- Méthode : les hectares sont les « people » de Mühlhofer et al. (2023), « a
  node-containing graph with people counts and geographical location » (§ 2.1.2 ;
  eux : WorldPop à 1 km), reliés aux services par des règles
  (`config/dependency_rules.yaml`, règle `population-depend-poste-proche` d'après
  leur Table C.3, ligne 10, et le texte de l'annexe C.1.3).
  Personnes touchées = Σ p_i · n_i (p_i : probabilité que l'hectare i soit sans
  service, n_i : ses habitants).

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
