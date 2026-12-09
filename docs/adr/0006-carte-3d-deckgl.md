# 0006 · Carte 3D : deck.gl sur MapLibre, bâtiments swissBUILDINGS3D

**Statut** : acceptée · décembre 2026

**Contexte.** L'étape 2 affiche la ville entière en 3D avec les bâtiments de
swisstopo. La carte 2D existe déjà (MapLibre, `map/`). Elle doit marcher dans
Firefox, car le Chrome de la personne n'a pas WebGL. Deux choix : CesiumJS (globe
complet) ou deck.gl par-dessus MapLibre.

**Décision.** deck.gl 9.4 dessine les bâtiments dans le contexte WebGL 2 de
MapLibre (`MapLibreOverlay`, mode `interleaved`), et MapLibre garde le fond de
carte, les repères, les liens et les cases de population. Une seule carte, pas de
deuxième moteur à maintenir.

| Élément | Source | Accès |
|---|---|---|
| Bâtiments | swissBUILDINGS3D (swisstopo), 3D Tiles | `3d.geo.admin.ch/ch.swisstopo.swissbuildings3d.3d/v1/tileset.json` ([docs.geo.admin.ch](https://docs.geo.admin.ch/visualize-data/3d-tiles.html)) |
| Relief | Mapterhorn (swissALTI3D en Suisse), encodage Terrarium | `tiles.mapterhorn.com/tilejson.json` ([mapterhorn.com](https://mapterhorn.com/attribution)) |
| Décalage d'altitude | REFRAME de swisstopo (rapport de géodésie 16-03) | `geodesy.geo.admin.ch/reframe/wgs84tolv95`, puis `besseltolhn95` |

**Altitudes.** Les tuiles de swisstopo sont en hauteur sur l'ellipsoïde WGS84,
le relief en altitude au-dessus du géoïde. Sans correction, les bâtiments
flotteraient d'environ 50 m. La page demande à REFRAME l'altitude LHN95 d'un point
à 0 m sur l'ellipsoïde au centre de la vue, et décale chaque tuile de cette
valeur. Si le service ne répond pas, les bâtiments restent sans correction et la
console le dit.

**Conséquences.**
- La 3D s'active avec le bouton « 3D » : deck.gl (2 Mo) n'est chargé qu'à ce moment.
- Rien n'est propre à Lausanne : le jeu de bâtiments couvre la Suisse et la vue part
  du contour de la ville. Une ville hors de Suisse n'aurait ni bâtiments ni décalage.
- Limite de deck.gl : ses couches ne sont pas drapées sur le relief MapLibre. Les
  bâtiments sont donc placés par leur altitude, pas posés sur le relief.
- Le cloud de développement bloque 3d.geo.admin.ch : le rendu se teste en local.
