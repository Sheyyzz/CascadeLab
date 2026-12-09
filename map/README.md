# Carte (étapes 1 et 2)

- Étape 1 : carte 2D d'un quartier, la panne se propage en direct.
- Étape 2 : carte 3D de Lausanne (deck.gl ou CesiumJS, choix à noter dans
  `docs/adr/`) avec les bâtiments swissBUILDINGS3D.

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
  repères plus pâles, comptés à part (« 1 hors zone »), la vue les inclut.

- la dernière simulation (`cascadelab simulate`, écrite dans
  `data/processed/<ville>/<zone>/simulation.json`) : sites en panne en orange,
  liens qui ont transmis la panne en trait plein orange, onglet « Scénario » avec la
  chronologie (instant médian, mode de panne, probabilité si elle est < 100 %), et
  la ligne « Simulation » dans la fiche. `fetch` et `liens` effacent ce fichier,
  car il ne correspond plus aux sites ou aux liens.

La frise temporelle et le lancement d'un scénario depuis la page arrivent ensuite.

## Confidentialité

La commande `cascadelab map` sert la page seulement sur cette machine
(127.0.0.1) et ne donne accès qu'à `map/` et `data/processed/` : ni les données
brutes, ni le code, ni la liste des fichiers. La carte précise des sites reste
locale ; la démo publique n'affichera que `data/demo/` (données floutées).

Fichiers : `index.html` (structure), `style.css` (charte), `app.js` (carte
MapLibre GL, chargée depuis unpkg ; fond de carte sans clé d'API).
