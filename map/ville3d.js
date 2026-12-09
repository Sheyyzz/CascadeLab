// CascadeLab · vue 3D : relief du terrain et bâtiments swissBUILDINGS3D (swisstopo),
// dessinés par deck.gl dans le même contexte WebGL 2 que MapLibre (mode « interleaved »,
// qui marche dans Firefox). Choix expliqué dans docs/adr/0006-carte-3d-deckgl.md.

// deck.gl en un seul fichier (expose window.deck), chargé seulement au passage en 3D
const DECK_URL = "https://unpkg.com/deck.gl@9.4.2/dist.min.js";
// Bâtiments en 3D Tiles, toute la Suisse, dernière publication (docs.geo.admin.ch, « 3D Tiles »)
const BUILDINGS_URL = "https://3d.geo.admin.ch/ch.swisstopo.swissbuildings3d.3d/v1/tileset.json";
// Relief : tuiles libres Mapterhorn (swissALTI3D en Suisse), TileJSON officiel
const TERRAIN_URL = "https://tiles.mapterhorn.com/tilejson.json";
// Service de transformation de swisstopo (REFRAME, rapport de géodésie 16-03)
const REFRAME = "https://geodesy.geo.admin.ch/reframe";
const PITCH_3D = 60; // inclinaison de la caméra en 3D (limite par défaut de MapLibre : 60°)

let overlay = null;
let buildingsProps = null; // props du calque des bâtiments, une fois prêts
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

// Les bâtiments sont en hauteur ellipsoïdale (WGS84), le relief en altitude au-dessus
// du géoïde. On demande à swisstopo l'altitude (LHN95) d'un point situé à 0 m sur
// l'ellipsoïde au centre de la vue : c'est le décalage à appliquer aux bâtiments
// (environ −50 m en Suisse). WGS84 → LV95 + hauteur Bessel, puis Bessel → LHN95.
async function geoidOffset([lon, lat]) {
  const a = await getJSON(`${REFRAME}/wgs84tolv95?easting=${lon}&northing=${lat}&altitude=0&format=json`);
  const b = await getJSON(
    `${REFRAME}/besseltolhn95?easting=${a.easting}&northing=${a.northing}&altitude=${a.altitude}&format=json`,
  );
  const dz = Number(b.altitude);
  if (!Number.isFinite(dz)) throw new Error("réponse REFRAME sans altitude");
  return dz;
}

async function createBuildings(map, onError) {
  const deck = await loadDeck();
  // deck.gl ne signale pas un tileset.json injoignable : on le vérifie avant
  await getJSON(BUILDINGS_URL).catch((err) => {
    throw new Error(`bâtiments swisstopo injoignables (${err.message})`);
  });
  let dz = 0;
  try {
    dz = await geoidOffset(map.getCenter().toArray());
  } catch (err) {
    console.warn("CascadeLab : décalage du géoïde non obtenu, bâtiments sans correction d'altitude", err);
  }
  // erreur de deck.gl (jeu de bâtiments injoignable, réseau bloqué…) : message à l'écran
  overlay = new deck.MapLibreOverlay({
    interleaved: true,
    layers: [],
    onError: (err) => onError(new Error(`bâtiments 3D non chargés (${err?.message ?? err})`)),
  });
  map.addControl(overlay);
  buildingsProps = {
    id: "batiments",
    data: BUILDINGS_URL,
    // recale chaque tuile sur le relief (voir geoidOffset)
    onTileLoad: (tile) => {
      if (tile.content?.cartographicOrigin) tile.content.cartographicOrigin[2] += dz;
    },
    onTileError: (tile, url, msg) => console.warn("CascadeLab : tuile 3D non chargée", url, msg),
  };
}

// Passe la carte en 3D (relief, bâtiments si `withBuildings`, caméra inclinée) ou en 2D.
// `onError(err)` affiche les erreurs qui arrivent plus tard (chargement des tuiles).
export async function setView3d(map, on, withBuildings, onError) {
  if (on) {
    if (!map.getSource("relief")) map.addSource("relief", { type: "raster-dem", url: TERRAIN_URL });
    map.setTerrain({ source: "relief" });
    map.easeTo({ pitch: PITCH_3D });
  } else {
    map.setTerrain(null);
    map.easeTo({ pitch: 0, bearing: 0 });
  }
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
  overlay.setProps({ layers: [new window.deck.Tile3DLayer({ ...buildingsProps, visible: on })] });
}
