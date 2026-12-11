// CascadeLab · vue 3D : relief du terrain et bâtiments swissBUILDINGS3D (swisstopo),
// dessinés par deck.gl dans le même contexte WebGL 2 que MapLibre (mode « interleaved »,
// qui marche dans Firefox). Choix expliqué dans docs/adr/0006-carte-3d-deckgl.md.

// deck.gl en un seul fichier (expose window.deck), chargé seulement au passage en 3D
const DECK_URL = "https://unpkg.com/deck.gl@9.4.2/dist.min.js";
// Bâtiments en 3D Tiles, toute la Suisse, dernière publication (docs.geo.admin.ch, « 3D Tiles »)
const BUILDINGS_URL = "https://3d.geo.admin.ch/ch.swisstopo.swissbuildings3d.3d/v1/tileset.json";
// Relief : tuiles libres Mapterhorn (swissALTI3D en Suisse), TileJSON officiel
const TERRAIN_URL = "https://tiles.mapterhorn.com/tilejson.json";
// Couleur unie des bâtiments (au lieu des toits et façades colorés de swisstopo), mate et
// non métallique (matériau PBR de glTF 2.0) : blanc cassé, ou ambre (--crise de la
// charte, éclairci) dans les hectares privés de courant à l'instant de la frise
const matiere = (r, g, b) => ({ baseColorFactor: [r / 255, g / 255, b / 255, 1], metallicFactor: 0, roughnessFactor: 1 });
const BLANC_CASSE = matiere(0xf4, 0xf3, 0xef);
const AMBRE = matiere(0xe3, 0xb6, 0x76);
// Lumière douce : ambiance forte et un soleil bas venant du sud-ouest (façades nuancées)
const LUMIERE = { ambiante: 0.75, soleil: 1.1, direction: [1, 1, -1.2] };
const PITCH_3D = 60; // inclinaison de la caméra en 3D (limite par défaut de MapLibre : 60°)

let overlay = null;
let buildingsProps = null; // props du calque des bâtiments, une fois prêts
let buildingsOn = false;
let zones = []; // hectares privés de courant : carrés [lon, lat] (masque deck.gl)
let masque = null; // MaskExtension, créée une fois
let creating = null;
let deckLoading = null;

function loadDeck() {
  deckLoading ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = DECK_URL;
    s.onload = () => resolve(window.deck);
    s.onerror = () => reject(new Error("deck.gl n'a pas pu être chargé"));
    document.head.append(s);
  });
  return deckLoading;
}

async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${res.status} ${url}`);
  return res.json();
}

async function createBuildings(map, onError) {
  const deck = await loadDeck();
  // deck.gl ne signale pas un tileset.json injoignable : on le vérifie avant
  await getJSON(BUILDINGS_URL).catch((err) => {
    throw new Error(`bâtiments swisstopo injoignables (${err.message})`);
  });
  // erreur de deck.gl (jeu de bâtiments injoignable, réseau bloqué…) : message à l'écran
  overlay = new deck.MapLibreOverlay({
    interleaved: true,
    layers: [],
    onError: (err) => onError(new Error(`bâtiments 3D non chargés (${err?.message ?? err})`)),
  });
  map.addControl(overlay);
  const { LightingEffect, AmbientLight, DirectionalLight, MaskExtension } = deck;
  overlay.setProps({
    effects: [
      new LightingEffect({
        ambiante: new AmbientLight({ color: [255, 255, 255], intensity: LUMIERE.ambiante }),
        soleil: new DirectionalLight({ color: [255, 250, 240], intensity: LUMIERE.soleil, direction: LUMIERE.direction }),
      }),
    ],
  });
  masque = new MaskExtension();
  buildingsProps = {
    data: BUILDINGS_URL,
    onTileError: (tile, url, msg) => console.warn("CascadeLab : tuile 3D non chargée", url, msg),
  };
}

// même matériau pour toute la tuile, avant que deck.gl ne la dessine
const peindre = (mat) => (tile) => {
  for (const m of tile.content?.gltf?.materials ?? []) m.pbrMetallicRoughness = { ...mat };
};

// Deux calques des mêmes bâtiments : blanc cassé hors des zones touchées, ambre dedans.
// Le partage se fait par un masque deck.gl (MaskExtension) dessiné avec les hectares.
function calques() {
  const { Tile3DLayer, SolidPolygonLayer } = window.deck;
  const avecZones = buildingsOn && zones.length > 0;
  const layers = [];
  if (avecZones)
    layers.push(new SolidPolygonLayer({ id: "zones-touchees", data: zones, getPolygon: (d) => d, operation: "mask" }));
  layers.push(
    new Tile3DLayer({
      ...buildingsProps,
      id: "batiments",
      visible: buildingsOn,
      onTileLoad: peindre(BLANC_CASSE),
      ...(avecZones ? { extensions: [masque], maskId: "zones-touchees", maskInverted: true } : {}),
    }),
    new Tile3DLayer({
      ...buildingsProps,
      id: "batiments-touches",
      visible: avecZones,
      onTileLoad: peindre(AMBRE),
      extensions: [masque],
      maskId: "zones-touchees",
    }),
  );
  return layers;
}

// Hectares privés de courant à l'instant de la frise : [lon, lat] des centres, 100 m de côté
export function setZonesTouchees(centres) {
  zones = centres.map(([lon, lat]) => {
    const dLat = 50 / 111_320;
    const dLon = 50 / (111_320 * Math.cos((lat * Math.PI) / 180));
    return [[lon - dLon, lat - dLat], [lon + dLon, lat - dLat], [lon + dLon, lat + dLat], [lon - dLon, lat + dLat]];
  });
  if (overlay && buildingsProps) overlay.setProps({ layers: calques() });
}

// Moins de bruit en 3D : numéros de routes, noms de rues, points d'intérêt et numéros
// d'adresse du fond de carte masqués ; remis en 2D
const BRUIT = /shield|housenumber|poi|highway_name|road_label|transportation_name|_ref/;
const bruitCache = new Map();
export function setCalme(map, on) {
  let couches = [];
  try {
    couches = map.getStyle()?.layers ?? [];
  } catch {
    return; // fond de carte pas encore chargé : rien à masquer
  }
  for (const l of couches) {
    if (l.type !== "symbol" || !BRUIT.test(l.id)) continue;
    if (on) {
      bruitCache.set(l.id, map.getLayoutProperty(l.id, "visibility") ?? "visible");
      map.setLayoutProperty(l.id, "visibility", "none");
    } else if (bruitCache.has(l.id)) map.setLayoutProperty(l.id, "visibility", bruitCache.get(l.id));
  }
}

// Passe la carte en 3D (relief, bâtiments si `withBuildings`, caméra inclinée) ou en 2D.
// `onError(err)` affiche les erreurs qui arrivent plus tard (chargement des tuiles).
export async function setView3d(map, on, withBuildings, onError) {
  if (on) {
    if (!map.getSource("relief")) map.addSource("relief", { type: "raster-dem", url: TERRAIN_URL });
    map.setTerrain({ source: "relief" });
    map.easeTo({ pitch: PITCH_3D, duration: 1200 });
  } else {
    map.setTerrain(null);
    map.easeTo({ pitch: 0, bearing: 0, duration: 900 });
  }
  setCalme(map, on);
  await setBuildings(map, on && withBuildings, onError);
}

export async function setBuildings(map, on, onError) {
  if (!on && !buildingsProps) return;
  // une seule création, même si 3D et « Bâtiments 3D » sont cliqués coup sur coup
  creating ??= createBuildings(map, onError).catch((err) => {
    creating = null; // on pourra réessayer
    throw err;
  });
  await creating;
  // deck.gl : un nouveau calque à chaque mise à jour (même id, l'état est repris), et
  // masqué par `visible` plutôt que retiré, sinon ses sous-calques déjà détruits
  // seraient réutilisés (« assertion failed » à l'initialisation du ScenegraphLayer).
  buildingsOn = on;
  overlay.setProps({ layers: calques() });
}
