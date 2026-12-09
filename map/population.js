// Zones de population : les hectares OFS STATPOP alimentés par un même poste
// électrique, fusionnés en une seule surface aux angles arrondis.
//
// 1. Fusion (union) : sur la grille de 100 m de l'OFS (coin sud-ouest e_sw, n_sw en
//    MN95), chaque case donne ses 4 côtés ; un côté partagé par deux cases du même
//    poste disparaît, les côtés restants forment les contours de la zone. Calcul exact
//    sur la grille : la somme des habitants ne change pas.
// 2. Lissage : algorithme de Chaikin (G. M. Chaikin, « An algorithm for high speed
//    curve generation », Computer Graphics and Image Processing 3(4), 1974,
//    p. 346-349), 2 passes. C'est un choix d'affichage : les bords arrondis ne
//    correspondent à aucune donnée, ils ne servent qu'au rendu (aucun calcul).
// 3. MN95 → WGS84 : formules approchées de swisstopo (« Formules approchées pour la
//    transformation entre des coordonnées de projection suisses et WGS84 », déc.
//    2016, § 4.1), comme cascadelab/core/geo.py.

const CHAIKIN_PASSES = 2; // choix d'affichage

export function lv95ToWgs84(e, n) {
  const y = (e - 2_600_000) / 1_000_000;
  const x = (n - 1_200_000) / 1_000_000;
  const lam = 2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x * x - 0.0436 * y ** 3;
  const phi =
    16.9023892 + 3.238272 * x - 0.270978 * y * y - 0.002528 * x * x - 0.0447 * y * y * x - 0.014 * x ** 3;
  return [(lam * 100) / 36, (phi * 100) / 36];
}

// Contours (anneaux fermés, en indices de la grille) de l'union des cases
function outlineRings(cells) {
  const key = (a, b) => `${a[0]},${a[1]}>${b[0]},${b[1]}`;
  const edges = new Map();
  for (const [i, j] of cells) {
    const c = [[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1]]; // sens trigonométrique
    for (let k = 0; k < 4; k++) {
      const a = c[k];
      const b = c[(k + 1) % 4];
      const back = key(b, a);
      if (edges.has(back)) edges.delete(back); // côté partagé : intérieur de la zone
      else edges.set(key(a, b), [a, b]);
    }
  }
  const from = new Map(); // sommet → côtés qui en partent
  for (const [a, b] of edges.values()) {
    const k = `${a[0]},${a[1]}`;
    if (!from.has(k)) from.set(k, []);
    from.get(k).push(b);
  }
  const rings = [];
  for (const [start, outs] of from) {
    while (outs.length) {
      const ring = [start.split(",").map(Number)];
      let next = outs.pop();
      while (`${next[0]},${next[1]}` !== start) {
        ring.push(next);
        next = from.get(`${next[0]},${next[1]}`).pop();
      }
      rings.push(ring);
    }
  }
  return rings;
}

// Chaikin (1974) sur un anneau fermé : chaque côté [P, Q] donne ¾P + ¼Q et ¼P + ¾Q
function chaikin(ring, passes) {
  let pts = ring;
  for (let p = 0; p < passes; p++) {
    const out = [];
    for (let k = 0; k < pts.length; k++) {
      const a = pts[k];
      const b = pts[(k + 1) % pts.length];
      out.push([0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]]);
      out.push([0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]]);
    }
    pts = out;
  }
  return pts;
}

const area = (r) => r.reduce((s, a, k) => s + a[0] * r[(k + 1) % r.length][1] - r[(k + 1) % r.length][0] * a[1], 0) / 2;
const inside = ([x, y], r) => {
  let c = false;
  for (let k = 0, l = r.length - 1; k < r.length; l = k++)
    if (r[k][1] > y !== r[l][1] > y && x < ((r[l][0] - r[k][0]) * (y - r[k][1])) / (r[l][1] - r[k][1]) + r[k][0]) c = !c;
  return c;
};

// Une surface (MultiPolygon WGS84) pour un ensemble de cases {e_sw, n_sw}
function zoneGeometry(cells) {
  const rings = outlineRings(cells.map((c) => [Math.round(c.e_sw / 100), Math.round(c.n_sw / 100)]));
  const outers = rings.filter((r) => area(r) > 0).map((r) => [r]);
  for (const hole of rings.filter((r) => area(r) < 0)) {
    const owner = outers.find(([o]) => inside([hole[0][0] + 0.5, hole[0][1] - 0.5], o) || inside(hole[0], o));
    owner?.push(hole);
  }
  const toLonLat = (r) => {
    const pts = chaikin(r, CHAIKIN_PASSES).map(([i, j]) => lv95ToWgs84(i * 100, j * 100));
    return [...pts, pts[0]];
  };
  return { type: "MultiPolygon", coordinates: outers.map((poly) => poly.map(toLonLat)) };
}

// Zones par poste : `parentOf` donne le poste de chaque hectare (lien poste → hectare)
export function populationZones(hectares, parentOf) {
  const groups = new Map();
  for (const f of hectares) {
    const p = f.properties;
    if (p.e_sw == null || p.n_sw == null) continue; // données d'avant la PR 19
    const poste = parentOf.get(p.id) ?? "";
    if (!groups.has(poste)) groups.set(poste, []);
    groups.get(poste).push(p);
  }
  return [...groups].map(([poste, cells]) => ({
    type: "Feature",
    geometry: zoneGeometry(cells),
    properties: { poste, cells: cells.map((c) => c.id) },
  }));
}
