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

**Altitudes.** Les bâtiments sont placés par l'altitude de leurs tuiles, sans
correction. Une première version décalait chaque tuile de l'écart entre
l'ellipsoïde et le géoïde (environ −50 m, service REFRAME de swisstopo). Sur le
vrai jeu de données, à Lausanne, ce décalage enterrait les bâtiments : seul le
haut de la tour Bel-Air dépassait du relief (essai du 9 décembre 2026). Il a donc
été retiré.

**Conséquences.**
- La 3D s'active avec le bouton « 3D » : deck.gl (2 Mo) n'est chargé qu'à ce moment.
- Rien n'est propre à Lausanne : le jeu de bâtiments couvre la Suisse et la vue part
  du contour de la ville. Une ville hors de Suisse n'aurait pas de bâtiments.
- Limite de deck.gl : ses couches ne sont pas drapées sur le relief MapLibre. Les
  bâtiments sont donc placés par leur altitude, pas posés sur le relief.
- Le cloud de développement bloque 3d.geo.admin.ch : le rendu se teste en local.
