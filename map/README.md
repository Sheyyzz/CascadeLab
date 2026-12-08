# Carte (étapes 1 et 2)

- Étape 1 : carte 2D d'un quartier, la panne se propage en direct.
- Étape 2 : carte 3D de Lausanne (deck.gl ou CesiumJS, choix à noter dans
  `docs/adr/`) avec les bâtiments swissBUILDINGS3D.

La carte lit les résultats du moteur (`cascadelab.core.Impact`), d'abord depuis
des fichiers, puis depuis l'API (étape 4). La démo publique n'affiche que
`data/demo/`.
