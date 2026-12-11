# Carte (étapes 1 et 2)

- Étape 1 : carte 2D d'un quartier, la panne se propage en direct.
- Étape 2 : toute la ville, en 2D ou en 3D (relief et bâtiments swissBUILDINGS3D,
  deck.gl sur MapLibre, voir `docs/adr/0006-carte-3d-deckgl.md`).

La maquette de référence est sur Figma (fichier « CascadeLab · Interface »,
écran « Écran · Simulation »). La page suit sa charte : Gantari, #424242,
#D5DEE3, #93B1C2, #FFFFFF, verre dépoli et arrondis.

## Lancer la carte

```bash
uv run cascadelab fetch --city lausanne   # une fois : sites du quartier → data/processed/
uv run cascadelab liens --city lausanne   # liens estimés entre les sites (facultatif)
uv run cascadelab simulate scenarios/exemple-panne-poste.yaml   # une panne à afficher (facultatif)
uv run cascadelab map --city lausanne     # ouvre http://127.0.0.1:8000/map/?city=lausanne&zone=demo
```

Options : `--zone ville` (toute la ville), `--port 8001` si le port 8000 est pris,
`--sans-ouvrir` pour ne pas lancer le navigateur. Une autre ville se lance de la
même façon (`--city geneve`) : la page lit la ville et la zone dans son adresse,
et leurs noms dans les données.

Avec `--zone ville`, la carte dessine le contour officiel de la commune (OSM) au lieu
du cercle du quartier, et cadre toute la ville.

Si la carte n'affiche pas le cercle de la zone, relancer
`uv run cascadelab fetch --city lausanne --offline` : cela réécrit le fichier avec
les informations de zone, sans retélécharger.

## Ce que la première version affiche

- le quartier (cercle de 1,5 km autour du CHUV) sur un fond OpenFreeMap ;
- les sites par type (énergie, santé, secours), avec une fiche au clic ;
- le panneau Couches (un interrupteur par groupe) et l'état des sites
  (tous « normal » tant que le moteur de propagation n'existe pas) ;
- les liens de `cascadelab liens` (facultatifs) : tracés en pointillés s'ils sont
  estimés, en trait plein s'ils viennent d'une donnée publiée. Dans la fiche d'un
  site, « Dépend de » et « Alimente » listent ses liens avec une étiquette
  « estimé » ou « donnée » ; le survol (ou le focus au clavier) donne la règle, la
  distance et la source.

- les postes cherchés autour de la zone (pour relier les sites proches du bord) :
  repères plus pâles, comptés à part (« 1 hors zone »). Ils sont cachés au départ
  (ils peuvent être des milliers, par exemple les antennes) : l'interrupteur « Hors
  zone » du panneau Couches les affiche avec leurs liens.
- chaque groupe de plusieurs types de sites se déplie (›) en sous-couches, avec un
  interrupteur par type (hôpitaux, cliniques…).

- la dernière simulation (`cascadelab simulate`, écrite dans
  `data/processed/<ville>/<zone>/simulation.json`) : sites en panne en orange,
  liens qui ont transmis la panne en trait plein orange, onglet « Scénario » avec la
  chronologie (instant médian, mode de panne, probabilité si elle est < 100 %), et
  la ligne « Simulation » dans la fiche. `fetch` et `liens` effacent ce fichier,
  car il ne correspond plus aux sites ou aux liens.

## Étape 2 : ville entière et 3D

- Chronologie du Scénario : les sites du même type tombés au même moment et de
  la même façon tiennent sur une ligne (« 120 antennes ») qui se déplie au clic.
- Au lancement, seules les couches **Énergie**, **Santé** et **Liens** sont affichées ;
  les autres (eau, télécoms, transports, population, bâtiments 3D, hors zone…)
  s'allument avec l'œil du panneau Couches (`SHOWN_AT_START` dans `app.js`).

- Boutons **2D / 3D** sous le zoom, et **N** pour remettre le nord en haut. En 3D, la
  carte s'incline, le relief apparaît (Mapterhorn) et les bâtiments de swisstopo
  (couche « Bâtiments 3D », qu'on peut couper), en gris clair uni de la charte (`BUILDING_MATERIAL` dans `ville3d.js`). Les repères se lèvent sur une tige
  dont le pied marque la position du site. Clic droit + glisser pour tourner.
- Nouveaux groupes dans Couches : **Eau**, **Télécoms** et **Transports** (sites
  rangés par leur couche `layer`), **Population** (une case de 100 m par hectare
  OFS STATPOP, orange pâle si elle est touchée par la simulation). Les habitants
  sont donnés en fourchette, car l'OFS publie « 3 » pour 1 à 3 habitants.
- La fiche d'un poste donne les habitants des hectares qu'il dessert, et l'onglet
  Scénario les personnes touchées (`people_affected` de `simulation.json`).
- Les liens poste → hectare ne sont pas tracés (trop nombreux) : ils servent aux
  totaux d'habitants.
- **Antennes regroupées** (groupe Télécoms, `GROUPED` dans `app.js`) : plusieurs
  antennes sont souvent sur le même toit. Les repères proches à l'écran
  (`CLUSTER_RADIUS_PX`) fusionnent en un seul qui affiche leur nombre, orange si
  l'une est en panne ; un clic zoome pour les séparer (regroupement de points de
  MapLibre, jusqu'au zoom `CLUSTER_MAX_ZOOM`). Leurs liens ne sont tracés que pour
  le site sélectionné, la fiche les résume (« 120 antennes »).  Seul l'affichage
  change : le graphe et les règles restent les mêmes.

La 3D a besoin d'accéder à `3d.geo.admin.ch`, `tiles.mapterhorn.com`
et `unpkg.com`. Si les bâtiments ne chargent pas, la page
le dit ; la 2D marche sans eux.

La frise temporelle et le lancement d'un scénario depuis la page arrivent ensuite.

## Confidentialité

La commande `cascadelab map` sert la page seulement sur cette machine
(127.0.0.1) et ne donne accès qu'à `map/` et `data/processed/` : ni les données
brutes, ni le code, ni la liste des fichiers. La carte précise des sites reste
locale ; la démo publique n'affichera que `data/demo/` (données floutées).

Fichiers : `index.html` (structure), `style.css` (charte), `app.js` (carte
MapLibre GL, chargée depuis unpkg ; fond de carte sans clé d'API), `ville3d.js`
(vue 3D : relief, bâtiments, deck.gl).

## Panneaux repliables

Pour laisser la place à la carte, les colonnes se replient en barres d'icônes
(Figma « Carte agrandie · panneaux repliables en rail »). À gauche : Scénario et
Couches ; à droite, avec une simulation : Chronologie, Liens et Briefing. Un clic
ouvre le panneau à côté de la barre, un seul par côté ; re-clic ou × le replie. Un
point ambre sur la Chronologie signale une simulation pas encore ouverte. Les
panneaux ouverts sont gardés d'une visite à l'autre (`localStorage`
`cascadelab-panneaux`).

## Visite guidée

Avec une simulation, la 4e icône de la barre de droite ouvre la visite guidée
(`map/visite.js`). Elle joue la frise lentement, d'une étape à l'autre (environ 8 s par
étape en « Lent », 4,5 s en « Normal »). La caméra vole vers les sites de l'étape, et
le panneau ainsi qu'un sous-titre sur la carte racontent ce qui se passe. Le récit ne
reprend que les faits de la simulation (sites, types, habitants OFS), sans IA. ‹ et ›
passent d'une étape à l'autre.

Les sites de l'étape portent une lueur floue qui respire, ambre quand ils tombent et
verte quand ils reviennent. Les liens activés qui mènent à ces sites sont tracés de la
même couleur, avec des tirets qui avancent de la source vers la cible. La caméra cadre
aussi ces sources. Les couleurs s'accumulent d'une étape à l'autre : un site tombé
reste ambre et un site revenu reste vert, avec une lueur fixe et plus douce que celle
de l'étape en cours. Pendant la visite, les repères, les liens de la panne, la population
et les compteurs de la frise suivent les étapes, et non plus l'instant de la frise : avec
des délais nuls, tout tombe à T + 0, et la visite montre l'ordre causal du moteur. Un lien
n'est vert que si sa cible est revenue et que sa source n'est plus en panne. Revenir à une étape montre l'état exact à cette étape. Avec « réduire les animations » du système, la lueur et les liens
restent fixes.

## Vue 3D

En 3D, les bâtiments swissBUILDINGS3D sont blanc cassé, et ambre dans les hectares
privés de courant à l'instant de la frise (masque deck.gl `MaskExtension` dessiné avec
les hectares de 100 m). Ils remplacent alors la carte de chaleur de la population. La
lumière est douce, venant du sud-ouest, et une brume claire estompe le lointain. Les
numéros de routes, les noms de rues, les points d'intérêt et les tiges des sites hors
panne sont masqués. Après « Lancer », la caméra survole la panne de départ puis recule
en plan large. Ce sont des choix de rendu seulement.

## Frise temporelle

Avec une simulation, une frise en bas de l'écran déroule la panne dans le temps
(maquette Figma « Frise temporelle »), sur une seule ligne : lecture, temps (« T + 30 min »), curseur
et nombre de sites par état à cet instant (point vert, ambre, bleu ; nom de l'état au
survol). Sur le curseur, les étapes sont des points ambre (des sites tombent) ou verts
(des sites reviennent). Le prochain rétablissement et les sources des délais
s'affichent au survol. Le curseur ou le bouton lecture (toute la
frise en 10 s) choisit un instant T ; repères, état des sites, hectares et liens de
la cascade montrent alors les sites en panne à T : tombés (instant médian `t_min`)
et pas encore rétablis (instant médian `r_min`). La frise ne fait que lire ces
instants du moteur, elle n'ajoute aucun délai. Un point marque chaque instant où
des sites tombent ou reviennent (détail au survol). L'échelle va jusqu'à deux fois
le dernier événement, arrondie à l'heure (1 h au moins) : c'est un choix
d'affichage, pas une donnée.

## Colonne Cascade

Avec une simulation, la colonne de droite (maquette Figma « Cascade ») donne les
chiffres de toute la simulation (sites touchés sur les sites de la zone, personnes
touchées OFS, liens activés) et deux vues :

- « Chronologie » : la panne de départ, puis les sites tombés, avec d'où vient la
  panne (source → cible) et le type de lien. Les sites du même type tombés ensemble
  sont regroupés sur une ligne qui se déplie ;
- « Liens activés » : les liens qui ont transmis la panne, regroupés par source et
  type de cible, avec leur origine (estimé ou donnée) et leur règle.

L'onglet Scénario à gauche lance une simulation depuis la page (maquette Figma
V2) : type d'événement (panne d'un site, ou événement local qui touche tous les
sites d'un rayon ; cyberattaque grisée en attendant le cyber range), site d'origine
(par défaut le poste le plus relié, comme les scénarios d'exemple), durée (vide :
durée ElCom pour un poste, sinon inconnue), nombre de tirages. « Lancer » envoie le
scénario au serveur de `cascadelab map` (`POST /api/simulate`, accepté seulement
depuis la carte elle-même), qui fait le même calcul que `cascadelab simulate`
(`cascadelab/engine/lancer.py`) puis recharge la page. Il faut avoir lancé
`cascadelab build` une fois. Dessous : le nom du dernier run, ses tirages et sa
graine.

## Briefing

Sous la colonne Cascade (maquette Figma « Carte · Briefing ») : résumé de la note de
crise de la dernière simulation (`briefing.json`). Sous-titre « faits du moteur ·
sans IA » ou « brouillon généré · à vérifier » (LLM local, chiffres vérifiés).
« Rédiger avec le LLM local » appelle `POST /api/briefing` du serveur `cascadelab
map` (même protection que `/api/simulate`) ; « Exporter » télécharge la note
complète en Markdown. Voir docs/briefing.md.

## Noms, clics et lisibilité

- Noms des sites : écrits par `cascadelab fetch` (`cascadelab/pipeline/sources/quartiers.py`).
  Nom officiel s'il existe (OSM, OFEN, OFSP), sinon « Type — Quartier », numéroté s'il y
  en a plusieurs du même type dans le même quartier (« Poste — Sous-Gare 2 »). Chaque
  site a aussi un code `TYP-QUA-NN` (ex. `PST-SOU-01`), en petit dans la fiche. Un nom
  déduit est signalé (« nom déduit », détail au survol). Quartier = quartier OSM de la
  commune du site (sinon la commune), comme l'adresse de Nominatim. Libellé seulement : aucun calcul.
- Instants : « Début (0 min) », puis « +56 min », « +1 h 41 ». La chronologie est
  rangée sous des étapes (« Début de la panne », « Propagation », « Rétablissement
  partiel », « Retour à la normale ») qui reprennent les instants médians de
  `simulation.json` (`t_min`, `r_min`). Chaque point de la frise ouvre la liste des
  sites tombés ou rétablis à cet instant (survol ; clic : la frise s'y place).
- Un clic sur un nom de site, où qu'il soit (frise, chronologie, liens activés,
  fiche) : fiche ouverte, carte centrée (grappe d'antennes séparée), liens amont et
  aval tracés, couche du site montrée le temps de la sélection si son œil était
  fermé. Dans « Liens activés », un clic sur « Source → Cible » surligne l'arête et
  cadre ses deux extrémités. La fiche sépare « Dépend de (amont) » et « Alimente /
  impacte (aval) ».
- Population : carte de chaleur (couche `heatmap` de MapLibre). Chaque hectare OFS
  devient un point (centre de la case) pondéré par ses habitants (plancher de 0,3
  pour que les hectares peu peuplés restent dans la nappe), rayon d'environ 300 m
  à tout zoom ; pendant une simulation, seuls les hectares touchés sont dessinés,
  en ambre. Rendu seulement : les chiffres viennent des hectares. Pas de polygone,
  pas de contour, rien de cliquable. Un clic sur une ligne « Population » de la
  chronologie allume la couche, cadre et met en avant ses hectares ; dans la fiche
  d'un poste, « Population desservie » met sa zone en avant au survol. Le chiffre
  affiché est le milieu de la fourchette due au secret statistique de l'OFS (1 à 3
  habitants publiés « 3 »), arrondi (« ~6 873 ») ; la fourchette exacte est en
  infobulle.
- Pendant une simulation, les repères non touchés sont atténués ; le chiffre « sites
  touchés » dit combien sont dans des couches masquées. Le compteur de la couche
  Liens compte les liens toujours tracés (« À la sélection » si tous ne le sont qu'à
  la sélection d'un site) ; avec une simulation, elle se déplie en « Liens de la
  panne » et « Autres liens ». Repères plus petits (29 px) ; pendant une simulation,
  ceux qui ne sont pas en panne sont plus petits et transparents dès l'ouverture.


## Onglet Données

Le mode « Données » de l'en-tête (maquette Figma « Écran · Données ») montre d'où
vient ce qui est sur la carte, sans état de panne :

- Sources : une ligne par source des sites (`source` des nœuds : OSM, OFEN, OFCOM,
  OFS STATPOP, GTFS), avec ses couches, son nombre de sites et sa licence (recopiée de
  `docs/sources.md`) ; la vérification OFSP des hôpitaux (attributs `ofsp_*`) et la
  source des durées de panne du scénario (CAIDI ElCom) ;
- Liens : nombre de liens, estimés ou issus d'une donnée, puis une ligne par règle
  avec sa méthode et sa référence (champs de `dependencies.geojson`) ;
- Version des données : zone, version du graphe (`graph/version.txt`), dates des
  fichiers des sites et des liens (date du fichier sur le disque) et de la simulation.

## Onglet Cyber range (étape 4)

Lit `data/processed/<ville>/<zone>/cyber.json`, écrit par `cascadelab cyber pont`
(voir `cyber-range/`). À gauche, les cibles du lab (compromise ou saine, preuve,
nœuds du graphe touchés) et l'état des automates ; à droite, les étapes ATT&CK de
l'attaque, les alertes et le résumé du copilote SOC. La carte et la frise montrent
la cascade déclenchée par l'attaque (dernière simulation). L'adresse garde le mode
(`#cyber`) et, tant que l'onglet est ouvert, la page relit `cyber.json` toutes les
5 s et se recharge quand le pont lance une nouvelle cascade.

## Pannes multiples, dépendances et fiche compacte

Maquette Figma : section « Pannes multiples et graphe de dépendances ».

- **Sites en panne** (onglet Scénario) : un tag par site, avec son décalage et sa durée.
  Liste vide = poste électrique le plus relié (auto), comme avant. Clic sur un tag : décalage
  par pas de 5 min et remise en service (durée par défaut, ElCom pour un poste, ou saisie).
  Chaque tag devient une panne de départ (`failures` avec `at_min` et `duration_min`) ; en
  événement local, chaque tag est le centre d'un événement. Les tags sont gardés le temps de
  la session (ils restent après « Lancer »).
- **Sur la carte** : clic droit sur un site (ajouter, ajouter avec un décalage, voir ses
  dépendances, ouvrir la fiche) ; Maj + clic pour ajouter ou retirer ; interrupteur
  « Sélectionner sur la carte » (curseur viseur, bandeau, Échap ou Terminer). Sites choisis :
  double anneau graphite (couleur de la panne de départ) et étiquette « Panne · +15 min ».
- **Onglet Liens** (colonne droite) : avec un site sélectionné, son graphe amont/aval sur un
  niveau (au-delà de 4 voisins, regroupés par type), puis ses liens avec origine, règle et
  source. Trait plein = donnée, pointillé = estimé, orange = activé par la simulation. Seuls
  les nœuds et liens du modèle sont montrés (pas de lien poste → poste). Sans sélection :
  liens activés, comme avant. Sans simulation, la colonne n'apparaît que pour les dépendances.
- **Chronologie** : une panne de départ décalée a sa propre étape (« Panne de départ
  décalée ») ; « N sites en panne initiale » quand plusieurs tombent ensemble.
- **Fiche compacte** : nom et état, panne (début → retour), habitants desservis, amont s'il
  y en a, aval résumé par type ; le reste replié dans « Détails » ; liens « Dépendances › » et
  « Ajouter aux pannes ».

## Bulle du site sélectionné

Au clic sur un repère, sa petite étiquette glisse à droite et s'ouvre en pilule
translucide : point d'état, nom, une ligne (panne début → retour, sites en aval) et « › »
(maquette Figma « Fiche de site · 3 variantes discrètes », variante A). Rien d'autre ne
couvre la carte. Un clic sur la bulle ouvre la fiche complète dans la colonne de droite
(onglet Liens), au-dessus du graphe des dépendances. Échap ou un clic sur la carte referme.
