// CascadeLab · carte des sites d'une ville (étape 1 du plan).
// Lit data/processed/<ville>/<zone>/nodes.geojson, produit par `cascadelab fetch`,
// et dependencies.geojson, produit par `cascadelab liens` (facultatif).
// Ouvrir avec `cascadelab map --city <ville>` : la carte reste sur cette machine.

import * as maplibregl from "https://unpkg.com/maplibre-gl@6.21.0/dist/maplibre-gl.mjs";
import { setView3d, setBuildings, setZonesTouchees } from "./ville3d.js";
import { initVisite } from "./visite.js";
import { initCyber } from "./cyber.js";
import { initBriefing } from "./briefing.js";
import { initVille } from "./ville.js";

const STYLE_URL = "https://tiles.openfreemap.org/styles/positron";
const SLUG = /^[a-z0-9-]+$/;

// Pictogrammes (constantes, jamais construits à partir des données)
// Icônes des tuiles « Événement initial » (traits, maquette Figma)
const ICONS_SCENARIO = {
  eclair: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M11.5 2 4.5 11h5l-1 7 7-9h-5Z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>',
  bouclier: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2.2 16 4.5v4.6c0 3.6-2.6 6.4-6 7.6-3.4-1.2-6-4-6-7.6V4.5Z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>',
  zone: '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7" fill="none" stroke="currentColor" stroke-width="1.2" stroke-dasharray="1.6 2"/><circle cx="10" cy="10" r="2.6" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>',
};
const ICONS = {
  eclair: '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M7 .8 2 7h3.5l-.9 4.2L10 4.8H6.5Z" fill="currentColor"/></svg>',
  croix: '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4.5 1h3v3.5H11v3H7.5V11h-3V7.5H1v-3h3.5Z" fill="currentColor"/></svg>',
  bouclier: '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 .8l4.5 1.7v3.3c0 2.6-1.9 4.6-4.5 5.4-2.6-.8-4.5-2.8-4.5-5.4V2.5Z" fill="currentColor"/></svg>',
  goutte: '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 .8C4 3.6 2.5 5.6 2.5 7.6a3.5 3.5 0 0 0 7 0C9.5 5.6 8 3.6 6 .8Z" fill="currentColor"/></svg>',
  antenne: '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 4.5 3.2 11h1.3L6 7.4 7.5 11h1.3Z" fill="currentColor"/><circle cx="6" cy="3.4" r="1.3" fill="currentColor"/></svg>',
  rail: '<svg viewBox="0 0 12 12" aria-hidden="true"><rect x="3" y="1.2" width="6" height="7.6" rx="1.6" fill="currentColor"/><path d="M4 11l1-2h2l1 2" stroke="currentColor" fill="none"/></svg>',
  personne: '<svg viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="3.5" r="2" fill="currentColor"/><path d="M2 11c0-2.5 1.8-4 4-4s4 1.5 4 4Z" fill="currentColor"/></svg>',
  batiment: '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 11V4l4-2.5L10 4v7Z" fill="none" stroke="currentColor"/><path d="M5 11V8h2v3" stroke="currentColor" fill="none"/></svg>',
  liens: '<svg viewBox="0 0 12 12" aria-hidden="true"><circle cx="2.5" cy="9.5" r="1.5" fill="currentColor"/><circle cx="9.5" cy="2.5" r="1.5" fill="currentColor"/><path d="M3.5 8.5l5-5" stroke="currentColor" stroke-dasharray="1.5 1.5"/></svg>',
  horsZone: '<svg viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="4.5" fill="none" stroke="currentColor" stroke-dasharray="1.5 1.5"/></svg>',
  point: '<svg viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="3" fill="currentColor"/></svg>',
};

// Groupes de la liste « Couches ». Un site entre dans un groupe par son type (kind)
// ou par sa couche (layer) : ce sont ceux du modèle, communs à toutes les villes
// (cascadelab/core/model.py, config/osm_tags.yaml).
const GROUPS = [
  { id: "energie", label: "Énergie", kinds: ["substation"], icon: ICONS.eclair },
  { id: "sante", label: "Santé", kinds: ["hospital", "clinic"], icon: ICONS.croix },
  {
    id: "secours",
    label: "Secours",
    kinds: ["police", "fire_station", "ambulance_station"],
    icon: ICONS.bouclier,
  },
  { id: "eau", label: "Eau", layer: "eau", kinds: [], icon: ICONS.goutte },
  { id: "telecoms", label: "Télécoms", layer: "telecoms", kinds: [], icon: ICONS.antenne },
  { id: "transports", label: "Transports", layer: "transports", kinds: [], icon: ICONS.rail },
];
// Les hectares de population (OFS STATPOP) sont dessinés en carte de chaleur, pas en repères
const HECTARE = "hectare";
const OTHER = { id: "autres", label: "Autres", kinds: [], icon: ICONS.point };

const KINDS = {
  substation: ["poste électrique", "postes électriques"],
  hospital: ["hôpital", "hôpitaux"],
  clinic: ["clinique", "cliniques"],
  police: ["poste de police", "postes de police"],
  fire_station: ["caserne de pompiers", "casernes de pompiers"],
  ambulance_station: ["base d'ambulances", "bases d'ambulances"],
  water_pumping: ["station de pompage", "stations de pompage"],
  water_treatment: ["station de traitement d'eau", "stations de traitement d'eau"],
  water_reservoir: ["réservoir", "réservoirs"],
  antenna: ["antenne", "antennes"],
  metro_station: ["station de métro", "stations de métro"],
  tram_stop: ["arrêt de tram", "arrêts de tram"],
  bus_stop: ["arrêt de bus", "arrêts de bus"],
  hectare: ["hectare", "hectares"],
};

// États affichés. Étape 1 : un site est normal ou en panne dans la dernière simulation
// (`cascadelab simulate`) ; la réparation arrive à l'étape 2.
const STATES = [
  { id: "normal", label: "Normal", color: "var(--normal)" },
  { id: "panne", label: "En panne", color: "var(--crise)" },
  { id: "reparation", label: "En réparation", color: "var(--reparation)" },
];
// Modes de panne du moteur (Rinaldi et al. 2001)
const MODES = { initiale: "panne de départ", cascade: "par cascade", cause_commune: "événement local" };
// moteur de la dernière simulation : Monte-Carlo, ou GNN (cascadelab gnn entrainer)
const moteurTexte = (sim) => {
  const ms = sim.runtime_ms != null ? ` · ${sim.runtime_ms < 10 ? sim.runtime_ms.toFixed(1) : fmt(Math.round(sim.runtime_ms))} ms` : "";
  return sim.model === "gnn" ? `GNN${ms}` : `Monte-Carlo · ${fmt(sim.n_runs ?? 0)} tirages${ms}`;
};
let SIM = null; // dernière simulation (simulation.json), ou null
let T_NOW = null; // instant choisi sur la frise, en minutes depuis T0 (null : pas de frise)
let hectareOf = new Map(); // id → propriétés des hectares de population
let NAMES = new Map(); // id → { name, genere, code } (voir buildNames)
let HIDDEN = new Set();
let POP_ROW = null; // ligne « Population » du panneau Couches // clés (types de sites, population…) masquées sur la carte
// Action unifiée au clic sur un lieu (frise, chronologie, liens, fiche), branchée sur la
// carte dans main() : sélectionner, centrer, tracer les liens, montrer sa couche
let focusSite = () => {};
let focusLink = () => {};
let focusCells = () => {};
let highlightCells = () => {};
let afterHiddenChange = () => {};
let afterHiddenScenario = () => {}; // onglet Scénario : nombre de sites masqués
const IGNORER_KEY = "cascadelab-ignorer-masques"; // option « Ignorer les couches masquées »

// Sites en panne au départ, choisis dans l'onglet Scénario (tags) ou sur la carte (clic
// droit, Maj + clic, mode « Sélectionner sur la carte ») : { id, at_min, duration_min }.
// Gardés le temps de la session, pour les retrouver après « Lancer » (la page se recharge).
const PANNES_KEY = "cascadelab-pannes";
let PANNES = [];
let PICK = false; // mode « Sélectionner sur la carte »
let renderTags = () => {}; // tags de l'onglet Scénario
let afterPannes = () => {}; // anneaux des repères, branchés sur la carte dans main()
let showDeps = () => {}; // onglet Liens : graphe du site, branché dans main()
let surligner = () => {}; // onglet Briefing : sites surlignés sur la carte, branché dans main()
let placerFrise = () => {}; // onglet Briefing : frise placée à un instant (renderFrise)
let pauseVisite = () => {}; // visite guidée mise en pause quand on quitte son onglet
let allKinds = new Map(); // id → type de site (kind)
const isPanne = (id) => PANNES.some((p) => p.id === id);
const decalage = (min) => (min ? `+${duree(min)}` : "0 min");
function savePannes() {
  sessionStorage.setItem(PANNES_KEY, JSON.stringify(PANNES));
  renderTags();
  afterPannes();
}
function togglePanne(id) {
  if (isPanne(id)) PANNES = PANNES.filter((p) => p.id !== id);
  else PANNES.push({ id, at_min: 0, duration_min: null });
  savePannes();
}
function setPick(on) {
  PICK = on;
  document.body.classList.toggle("mode-choix", on);
  $("bandeau-choix").hidden = !on;
  renderTags();
}

// Espace occupé par les panneaux, pour cadrer la carte à côté
const PADDING = { top: 80, bottom: 60, left: 20 + 320 + 40, right: 20 + 44 + 40 };

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const fmt = (n) => Number(n).toLocaleString("fr-FR");
const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const LABEL_ORDER = ["hospital", "substation", "clinic", "fire_station", "ambulance_station", "police"];
const labelRank = (kind) => (LABEL_ORDER.includes(kind) ? LABEL_ORDER.indexOf(kind) : LABEL_ORDER.length);
const overlaps = (a, b, gap = 0) =>
  a.left < b.right + gap && b.left < a.right + gap && a.top < b.bottom + gap && b.top < a.bottom + gap;
// OSM donne la tension en volts, parfois plusieurs valeurs : "220000;125000" → "220 / 125 kV"
const formatVoltage = (v) => {
  const kv = String(v).split(";").map((x) => Number(x) / 1000);
  return kv.every(Number.isFinite) ? `${kv.join(" / ")} kV` : String(v);
};
const groupOf = (p) => GROUPS.find((g) => g.kinds.includes(p.kind) || (g.layer && g.layer === p.layer)) ?? OTHER;
const kindLabel = (kind, n = 1) => (KINDS[kind] ?? [kind, kind])[n > 1 ? 1 : 0];
// Nom affiché et code d'un site : écrits par `cascadelab fetch`
// (cascadelab/pipeline/sources/quartiers.py) : nom officiel, sinon « Poste — Quartier 2 ».
// Un nom déduit du quartier est signalé (infobulle « nom déduit »).
function buildNames(features) {
  const names = new Map();
  for (const f of features) {
    const p = f.properties;
    const name = p.nom || p.name || p.osm_name || p.id;
    const pourquoi = p.nom_osm ? `nom OSM générique « ${p.nom_osm} »` : "pas de nom dans les données";
    const genere = p.nom_origine === "déduit" ? `Nom déduit : ${pourquoi}, quartier (${p.quartier})` : null;
    names.set(p.id, { name, genere, code: p.code ?? null });
  }
  return names;
}
const siteName = (id) => NAMES.get(id)?.name ?? (hectareOf.has(id) ? "Hectare" : id);
// Bouton « nom du site » : même action partout (focusSite)
function siteLink(id, text = siteName(id)) {
  const b = el("button", "lien-site", text);
  const genere = NAMES.get(id)?.genere;
  b.title = genere ? `${text} · ${genere.toLowerCase()}` : text;
  b.addEventListener("click", (ev) => {
    ev.stopPropagation();
    focusSite(id);
  });
  return b;
}
const outside = (f) => f.properties.hors_zone === true; // source cherchée autour de la zone
// On masque les sites par sous-couche (type de site). Les sites hors zone (et leurs
// liens) ont leur propre interrupteur, coupé au départ : ils peuvent être des milliers
// (antennes cherchées jusqu'à 40 km).
const HORS_ZONE = "hors_zone";
const siteKey = (f) => (outside(f) ? HORS_ZONE : f.properties.kind);
// Couches affichées au lancement (choix de la personne) ; les autres s'allument avec l'œil
const SHOWN_AT_START = new Set(["energie", "sante", "liens"]);
// Groupes très denses (plusieurs antennes par toit) : repères proches fusionnés en un
// seul avec leur nombre (regroupement de points de MapLibre, « cluster »), séparés en
// zoomant ; leurs liens ne sont tracés que pour le site sélectionné.
const GROUPED = new Set(["telecoms"]);
const isGrouped = (f) => GROUPED.has(groupOf(f.properties).id);
const CLUSTER_RADIUS_PX = 40; // écart à l'écran en dessous duquel deux repères fusionnent
const CLUSTER_MAX_ZOOM = 17; // au-delà, chaque repère est affiché seul
const simOf = (f) => SIM?.sites?.[f.properties.id] ?? null;
// Un site est en panne à l'instant T s'il est tombé (instant médian t_min) et pas encore
// rétabli (instant médian r_min). Sans frise, on montre toute la simulation.
// Pendant la visite guidée, l'état vient des étapes déjà montrées (VISITE_BAS = sites
// en panne à l'étape affichée) : la panne s'étend étape par étape au lieu d'apparaître
// d'un coup quand les délais sont nuls.
let VISITE_BAS = null;
const isDown = (s) =>
  VISITE_BAS
    ? VISITE_BAS.has(s)
    : (s?.p ?? 0) > 0 && (T_NOW == null || ((s.t_min ?? 0) <= T_NOW && (s.r_min == null || T_NOW < s.r_min)));
const stateOf = (f) => (isDown(simOf(f)) ? "panne" : "normal");
const pct = (x) => `${Math.round(x * 1000) / 10} %`.replace(".", ",");
const duree = (min) => (min < 60 ? `${fmt(Math.round(min))} min` : `${fmt(Math.round((min / 60) * 10) / 10)} h`);

function showError(...parts) {
  const box = $("error");
  box.replaceChildren(...parts.map((p) => (typeof p === "string" ? document.createTextNode(p) : p)));
  box.hidden = false;
}

// MapLibre dessine la carte avec WebGL 2. Sans lui (accélération graphique coupée,
// pilote bloqué), on explique quoi faire au lieu d'afficher une carte vide.
function hasWebGL2() {
  try {
    return !!document.createElement("canvas").getContext("webgl2");
  } catch {
    return false;
  }
}

function showWebGLHelp() {
  showError(
    "La carte a besoin de WebGL 2, qui est désactivé dans ce navigateur. ",
    "Dans Chrome ou Edge : Paramètres › Système › activer « Utiliser l'accélération graphique si disponible », puis Relancer. ",
    "Pour vérifier, ouvrir ",
    el("code", null, "chrome://gpu"),
    " (ligne WebGL2) ou ",
    el("code", null, "edge://gpu"),
    ".",
  );
}

// Zone de nodes.geojson en polygone GeoJSON (MultiPolygon), ou null si absente
function zoneShape(z) {
  if (z.center && z.radius_m) {
    const c = circlePolygon(z.center, z.radius_m);
    return { ...c, geometry: { type: "MultiPolygon", coordinates: [c.geometry.coordinates] } };
  }
  const o = z.outline;
  if (o?.type === "MultiPolygon" && Array.isArray(o.coordinates)) {
    return { type: "Feature", properties: {}, geometry: { type: "MultiPolygon", coordinates: o.coordinates } };
  }
  return null;
}

function circlePolygon([lon, lat], radiusM, steps = 96) {
  const ring = [];
  for (let i = 0; i <= steps; i++) {
    const a = (i / steps) * 2 * Math.PI;
    const dy = (radiusM * Math.sin(a)) / 111_320;
    const dx = (radiusM * Math.cos(a)) / (111_320 * Math.cos((lat * Math.PI) / 180));
    ring.push([lon + dx, lat + dy]);
  }
  return { type: "Feature", geometry: { type: "Polygon", coordinates: [ring] }, properties: {} };
}

function boundsOf(coords) {
  const b = new maplibregl.LngLatBounds(coords[0], coords[0]);
  for (const c of coords) b.extend(c);
  return b;
}

// Fond de carte discret, teinté aux couleurs de la charte
function tintBasemap(map) {
  for (const layer of map.getStyle().layers ?? []) {
    try {
      if (layer.type === "background") map.setPaintProperty(layer.id, "background-color", "#e6ebee");
      else if (layer.type === "fill" && /water/.test(layer.id))
        map.setPaintProperty(layer.id, "fill-color", "#bfd2dd");
      else if (layer.type === "fill" && /park|wood|grass|landcover/.test(layer.id))
        map.setPaintProperty(layer.id, "fill-color", "#dde6e3");
    } catch {
      /* couche sans cette propriété : on garde le style d'origine */
    }
  }
}

// Origine d'un lien : « estimé » (déduit par une règle) ou « donnée » (jeu de données publié)
const ORIGINS = {
  estime: { label: "estimé", desc: "Déduit par une règle : le vrai réseau n'est pas public." },
  donnee: { label: "donnée", desc: "Décrit tel quel par un jeu de données publié." },
};
const SOURCES = { osm: "OpenStreetMap", ofen: "OFEN", ofcom: "OFCOM", statpop: "OFS STATPOP" };

// Habitants d'un ensemble d'hectares, en fourchette : l'OFS publie « 3 » pour 1 à 3
// habitants (case masquée), on compte donc 1 à 3 pour ces cases.
// Affichage : milieu de la fourchette arrondi (« ~12 210 »), fourchette exacte en infobulle.
const approx = ({ min, max }) => (min === max ? fmt(max) : `~${fmt(Math.round((min + max) / 2))}`);
const rangeTitle = ({ min, max }, unit) =>
  min === max
    ? `${fmt(max)} ${unit} (OFS STATPOP)`
    : `Fourchette OFS : ${fmt(min)}–${fmt(max)} ${unit}. Secret statistique : l'OFS publie « 3 » ` +
      "pour 1 à 3 habitants. Valeur affichée : milieu de la fourchette, arrondi.";
function habitants(cells) {
  const r = { min: 0, max: 0 };
  for (const c of cells) {
    const n = Number(c.habitants) || 0;
    r.max += n;
    r.min += c.masque ? 1 : n;
  }
  const ha = `${fmt(cells.length)} hectare${cells.length > 1 ? "s" : ""}`;
  return { ...r, text: `${approx(r)} hab. · ${ha}`, title: `${rangeTitle(r, "habitants")} · ${ha}` };
}

const MAX_LIENS = 4; // au-delà, la liste est repliée derrière un résumé par type

// Adresse depuis les tags OSM addr:* (aucun service de géocodage)
function formatAddress(p) {
  const rue = [p["addr:street"] ?? p["addr:place"], p["addr:housenumber"]].filter(Boolean).join(" ");
  const ville = [p["addr:postcode"], p["addr:city"]].filter(Boolean).join(" ");
  return [rue, ville].filter(Boolean).join(", ");
}

// Une seule info-bulle pour tous les liens, placée à gauche de la fiche (position fixe :
// elle n'est pas coupée quand la liste défile)
let tip = null;
function showTip(li, build) {
  if (!tip) {
    tip = el("div", "lien-info");
    tip.setAttribute("role", "tooltip");
    document.body.append(tip);
  }
  tip.replaceChildren(...build());
  tip.hidden = false;
  const fiche = li.closest(".fiche") ?? li;
  const r = li.getBoundingClientRect();
  const f = fiche.getBoundingClientRect();
  const top = Math.max(8, Math.min(r.top - 6, window.innerHeight - tip.offsetHeight - 8));
  tip.style.top = `${top}px`;
  tip.style.left = `${Math.max(8, f.left - tip.offsetWidth - 12)}px`;
}
const hideTip = () => {
  if (tip) tip.hidden = true;
};

function linkItem(link, otherId, sources) {
  const p = link.properties;
  const origin = ORIGINS[p.origin] ?? ORIGINS.estime;
  const li = el("li", "lien");
  // clic : aller à l'autre site (remonter ou descendre la chaîne de la cascade)
  // repli : aucune source sous le seuil de la règle, la plus proche sans seuil
  li.append(siteLink(otherId), el("span", "tag", p.repli ? `${origin.label} · repli` : origin.label));

  const build = () => {
    const rows = [el("p", "lien-titre", origin.desc)];
    const line = (term, value) => {
      const row = el("p");
      row.append(el("span", "muted", `${term} : `), value);
      rows.push(row);
    };
    if (p.method) line("Règle", p.method);
    if (p.repli) line("Confiance", "faible : aucun poste sous le seuil de la règle, le plus proche est pris");
    if (p.distance_m != null) line("Distance", `${fmt(Math.round(p.distance_m))} m à vol d'oiseau`);
    const src = [...new Set([sources.get(p.source), sources.get(p.target)])]
      .map((s) => SOURCES[s] ?? s ?? "?")
      .join(", ");
    line("Source", p.reference ? `sites ${src} · méthode ${p.reference}` : `sites ${src}`);
    rows.push(el("p", "micro muted", p.rule ?? ""));
    return rows;
  };
  li.addEventListener("mouseenter", () => showTip(li, build));
  li.addEventListener("mouseleave", hideTip);
  return li;
}

// Longue liste : résumé par type (« 5 hôpitaux · 3 postes de police »), liste repliée
function linkList(title, items, kinds) {
  const wrap = el("div");
  wrap.append(el("dt", null, `${title} · ${items.length} site${items.length > 1 ? "s" : ""}`));
  if (!items.length) {
    wrap.append(el("dd", "muted", "aucun site"));
    return wrap;
  }
  const ul = el("ul", "liens");
  ul.append(...items);
  ul.addEventListener("scroll", hideTip);
  const dd = el("dd");
  if (items.length <= MAX_LIENS) {
    dd.append(ul);
  } else {
    const counts = {};
    for (const k of kinds) counts[k] = (counts[k] ?? 0) + 1;
    const details = el("details", "liens-replies");
    const summary = el("summary");
    summary.append(
      el("span", null, Object.entries(counts).map(([k, n]) => `${n} ${kindLabel(k, n)}`).join(" · ")),
      el("span", "micro muted voir", "voir la liste"),
    );
    details.addEventListener("toggle", () => {
      summary.lastChild.textContent = details.open ? "masquer" : "voir la liste";
      hideTip();
    });
    details.append(summary, ul);
    dd.append(details);
  }
  wrap.append(dd);
  return wrap;
}

// Fiche au clic sur un site, version compacte (maquette Figma « Fiche de site · compacte ») :
// nom et état, panne, habitants desservis, amont s'il y en a, aval résumé par type ;
// le reste (adresse, tension, OFSP, source…) replié dans « Détails ».
function buildFiche(f, links) {
  const p = f.properties;
  const id = p.id;
  const group = groupOf(p);
  const state = STATES.find((s) => s.id === stateOf(f));
  const root = el("div", "fiche fiche-colonne");

  const head = el("div", "fiche-head");
  const title = el("div");
  const h3 = el("h3", null, siteName(id));
  h3.title = siteName(id);
  title.append(h3);
  const genere = NAMES.get(id)?.genere;
  const code = NAMES.get(id)?.code;
  // une ligne : code (ou type) · état ; type complet et origine du nom au survol
  const sub = el("p", "micro muted", code || capitalize(kindLabel(p.kind)));
  sub.title = `${capitalize(kindLabel(p.kind))} · ${group.label.toLowerCase()}${genere ? ` · ${genere}` : ""}`;
  const etat = el("span", "etat", state.label);
  etat.style.setProperty("--etat", state.color);
  const ligne2 = el("div", "fiche-sous");
  ligne2.append(sub, etat);
  title.append(ligne2);
  head.append(title);
  root.append(head, el("hr"));

  const dl = el("dl", "fiche-lignes");
  const ligne = (term, value, muted = false) => {
    const wrap = el("div");
    const dd = el("dd", muted ? "muted" : null);
    dd.append(value);
    wrap.append(el("dt", null, term), dd);
    dl.append(wrap);
  };
  const sim = simOf(f);
  if (sim && sim.p > 0) {
    const fin = sim.r_min != null ? duree(sim.r_min) : "?";
    const v = `${duree(sim.t_min ?? 0)} → ${fin}${sim.p < 1 ? ` · ${pct(sim.p)}` : ""}`;
    const span = el("span", null, v);
    span.title =
      (SIM.model === "gnn"
        ? `${capitalize(MODES[sim.mode] ?? sim.mode)} · probabilité prédite par le GNN : ${pct(sim.p)}`
        : `${capitalize(MODES[sim.mode] ?? sim.mode)} · en panne dans ${pct(sim.p)} des ${fmt(SIM.n_runs)} tirages`) +
      (sim.r_min == null ? " · pas de retour connu avant l'horizon" : "");
    ligne("Panne", span);
  } else if (SIM) ligne("Panne", "reste en marche", true);

  let aval = null;
  if (links) {
    const up = links.list.filter((l) => l.properties.target === id).map((l) => l.properties.source);
    const down = links.list.filter((l) => l.properties.source === id).map((l) => l.properties.target);
    const cellIds = links.served.filter((l) => l.properties.source === id).map((l) => l.properties.target);
    if (cellIds.length) {
      // survol : zone desservie en surbrillance ; clic : couche Population et cadrage
      const h = habitants(cellIds.map((i) => hectareOf.get(i)));
      // valeur courte sur une ligne ; fourchette et hectares au survol
      const b = el("button", "lien-site", approx(h));
      b.title = `${h.title}\nClic : voir la zone desservie sur la carte`;
      b.addEventListener("mouseenter", () => highlightCells(cellIds));
      b.addEventListener("mouseleave", () => highlightCells(null));
      b.addEventListener("click", () => focusCells(cellIds, true));
      ligne("Habitants", b);
    }
    if (up.length) ligne("Dépend de", up.length === 1 ? siteLink(up[0]) : `${up.length} sites`);
    if (down.length) {
      ligne("Sites en aval", fmt(down.length));
      const counts = {};
      for (const t of down) {
        const k = links.kinds.get(t) ?? "?";
        counts[k] = (counts[k] ?? 0) + 1;
      }
      const sorted = Object.entries(counts).sort((a, b) => b[1] - a[1]);
      const parts = sorted.slice(0, 3).map(([k, n]) => `${n} ${kindLabel(k, n)}`);
      const reste = sorted.slice(3).reduce((s, [, n]) => s + n, 0);
      if (reste) parts.push(`${reste} autres`);
      aval = el("p", "micro muted fiche-resume", parts.join(" · "));
    }
    if (!up.length && !down.length && !cellIds.length) ligne("Liens", "aucun lien trouvé par les règles", true);
  } else ligne("Liens", "pas encore estimés : cascadelab liens", true);
  root.append(dl);
  if (aval) root.append(aval);

  // Détails repliés
  const det = el("dl");
  const add = (term, value) => {
    const wrap = el("div");
    const dd = el("dd");
    dd.append(value);
    wrap.append(el("dt", null, term), dd);
    det.append(wrap);
  };
  const adresse = formatAddress(p);
  if (adresse) add("Adresse", adresse);
  if (p.operator) add("Exploitant", p.operator);
  if (p.kind === "substation") {
    // OSM : tag voltage en volts ; OFEN : tout poste du jeu est > 36 kV (périmètre du jeu)
    const parts = [];
    if (p.voltage) parts.push(`${formatVoltage(p.voltage)} (OSM)`);
    // un poste OSM marqué > 36 kV (tags voltage ou substation=transmission) n'est pas
    // dans le jeu OFEN : sa tension OSM suffit
    if (p.tension_origine === "ligne_ofen") {
      // poste OSM dont le contour contient l'extrémité d'une ligne OFEN > 36 kV
      // (cascadelab/pipeline/clean/conflate.py)
      const v = p.tension_ofen ? formatVoltage(p.tension_ofen) : p.tension;
      parts.push(`${v} (ligne OFEN raccordée)`);
    } else if (p.tension && p.source === "osm") {
      if (!p.voltage) parts.push(`${p.tension} (OSM, substation=transmission)`);
    } else if (p.tension) parts.push(`${p.tension} (OFEN)`);
    add("Tension", parts.join(" · ") || "non publiée dans les données");
    // poste du chemin de fer (16,7 Hz ou continu) : n'alimente aucun site civil
    if (p.reseau === "traction") add("Réseau", "traction ferroviaire, hors réseau public 50 Hz");
  } else if (p.voltage) add("Tension", formatVoltage(p.voltage));
  // Vérification avec la liste officielle de l'OFSP (cascadelab/pipeline/clean/verif_hopitaux.py)
  if (p.ofsp_statut) {
    const avant = p.ofsp_statut === "reclasse" ? "Tagué hôpital dans OSM. " : "";
    add("Liste OFSP", avant + p.ofsp_raison);
    if (p.ofsp_etablissement) add("Établissement", p.ofsp_etablissement);
    if (p.ofsp_type) add("Type OFS", p.ofsp_type);
    // lits et patients présents en moyenne (journées de soins ÷ jours de l'année) ;
    // « au plus » : établissement qui hospitalise sur plusieurs sites, total non publié par site
    if (p.ofsp_patients != null) {
      const an = p.ofsp_annee ? ` ${p.ofsp_annee}` : "";
      const auPlus = p.ofsp_patients_exact ? "" : "au plus ";
      const tout = p.ofsp_patients_exact ? "" : ` (établissement entier, ${p.ofsp_sites_hosp} sites d'hospitalisation)`;
      if (p.ofsp_lits != null) add(`Lits (OFSP${an})`, `${auPlus}${fmt(Math.round(p.ofsp_lits))}${tout}`);
      add("Patients présents", `${auPlus}${fmt(Math.round(p.ofsp_patients))} en moyenne${tout}`);
    }
  }
  if (p.operateur) add("Opérateur", p.operateur); // antennes (OFCOM)
  if (p.technologies) add("Technologies", String(p.technologies).replaceAll(",", ", "));
  if (p.puissance) add("Puissance", p.puissance);
  if (p.type_station) add("Type de station", p.type_station);
  if (p.lignes) add("Lignes", p.lignes); // GTFS
  if (p.beds) add("Lits", String(p.beds));
  if (p.emergency && p.emergency !== "no") add("Urgences", p.emergency === "yes" ? "oui" : p.emergency);
  if (p.hors_zone) add("Hors de la zone", "cherché autour de la zone pour relier les sites proches du bord");
  add("Source", `${SOURCES[p.source] ?? p.source ?? "?"} · ${id}`);
  const details = el("details", "fiche-details");
  details.append(el("summary", "micro muted", "Détails"), det);
  root.append(details);

  root.append(el("hr"));
  const actions = el("div", "fiche-actions");
  const pan = el("button", "lien-action", isPanne(id) ? "Retirer des pannes" : "Ajouter aux pannes");
  pan.addEventListener("click", () => {
    togglePanne(id);
    pan.textContent = isPanne(id) ? "Retirer des pannes" : "Ajouter aux pannes";
  });
  actions.append(pan);
  root.append(actions);
  return root;
}

// Une ligne pour la bulle du site : panne (début → retour) ou état, et sites en aval
function resumeBulle(f, links) {
  const parts = [];
  const sim = simOf(f);
  if (sim && sim.p > 0) parts.push(`${duree(sim.t_min ?? 0)} → ${sim.r_min != null ? duree(sim.r_min) : "?"}`);
  else parts.push(STATES.find((s) => s.id === stateOf(f)).label.toLowerCase());
  const down = links ? links.list.filter((l) => l.properties.source === f.properties.id).length : 0;
  if (down) parts.push(`${fmt(down)} en aval`);
  return parts.join(" · ");
}

// Anneaux d'un repère choisi comme panne de départ, avec son décalage
function setRing(pin, id) {
  const p = PANNES.find((x) => x.id === id);
  pin.classList.toggle("choisi", !!p);
  if (p) pin.dataset.decalage = `Panne · ${decalage(p.at_min)}`;
  else delete pin.dataset.decalage;
}

// Menu au clic droit sur un site
let siteMenu = null;
function hideSiteMenu() {
  if (siteMenu) siteMenu.hidden = true;
}
function showSiteMenu(id, x, y) {
  if (!siteMenu) {
    siteMenu = el("div", "menu-site glass");
    siteMenu.setAttribute("role", "menu");
    document.body.append(siteMenu);
    document.addEventListener("click", hideSiteMenu);
    document.addEventListener("contextmenu", (ev) => {
      if (!siteMenu.contains(ev.target)) hideSiteMenu();
    });
  }
  const f = NAMES.get(id);
  siteMenu.replaceChildren(el("p", "micro muted menu-titre", f?.name ?? id));
  const item = (label, action, extra) => {
    const b = el("button", "menu-item");
    b.setAttribute("role", "menuitem");
    b.append(el("span", null, label));
    if (extra) b.append(el("span", "micro muted", extra));
    b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      hideSiteMenu();
      action();
    });
    siteMenu.append(b);
  };
  if (isPanne(id)) item("Retirer des sites en panne", () => togglePanne(id));
  else {
    item("Ajouter aux sites en panne", () => togglePanne(id), "0 min");
    item("Ajouter avec un décalage…", () => {
      togglePanne(id);
      $("tab-scenario").click();
      openTagPop(id);
    });
  }
  siteMenu.append(el("hr"));
  item("Voir ses dépendances", () => {
    focusSite(id);
    showDeps(id, true);
  });
  item("Ouvrir la fiche", () => focusSite(id));
  siteMenu.hidden = false;
  const w = siteMenu.offsetWidth;
  const h = siteMenu.offsetHeight;
  siteMenu.style.left = `${Math.min(x + 4, window.innerWidth - w - 8)}px`;
  siteMenu.style.top = `${Math.min(y + 4, window.innerHeight - h - 8)}px`;
}

// Fenêtre d'un tag : décalage et remise en service de ce site
let tagPop = null;
function hideTagPop() {
  if (tagPop) tagPop.hidden = true;
}
function openTagPop(id) {
  const tag = document.querySelector(`.tag-panne[data-id="${CSS.escape(id)}"]`);
  const p = PANNES.find((x) => x.id === id);
  if (!tag || !p) return;
  if (!tagPop) {
    tagPop = el("div", "tag-pop glass");
    tagPop.addEventListener("click", (ev) => ev.stopPropagation());
    document.body.append(tagPop);
    document.addEventListener("click", hideTagPop);
  }
  const kind = allKinds.get(id);
  const head = el("div");
  head.append(el("p", "fort", siteName(id)), el("p", "micro muted", `${capitalize(kindLabel(kind ?? "?"))} · panne de départ`));

  // décalage par pas de 5 min
  const val = el("span", "fort", "");
  const show = () => (val.textContent = p.at_min ? `+${duree(p.at_min)} après le départ` : "dès le départ (0 min)");
  const pas = (d) => {
    const b = el("button", "pas", d < 0 ? "−" : "+");
    b.type = "button";
    b.addEventListener("click", () => {
      p.at_min = Math.max(0, (p.at_min ?? 0) + d);
      show();
      savePannes();
    });
    return b;
  };
  show();
  const stepper = el("div", "stepper");
  stepper.append(pas(-5), val, pas(5));

  // remise en service : durée par défaut (ElCom pour un poste) ou saisie
  const seg = el("div", "segmented track mini");
  const input = el("input", "champ");
  Object.assign(input, { type: "number", min: 1, step: 1, placeholder: "min" });
  input.value = p.duration_min ?? "";
  input.hidden = p.duration_min == null;
  const segBtn = (label, saisie) => {
    const b = el("button", `seg${(p.duration_min != null) === saisie ? " active" : ""}`, label);
    b.type = "button";
    b.addEventListener("click", () => {
      for (const x of seg.children) x.classList.toggle("active", x === b);
      input.hidden = !saisie;
      p.duration_min = saisie ? Number(input.value) || 60 : null;
      if (saisie) input.value = p.duration_min;
      savePannes();
    });
    return b;
  };
  seg.append(segBtn(kind === "substation" ? "ElCom (défaut)" : "Par défaut", false), segBtn("Durée saisie", true));
  input.addEventListener("change", () => {
    p.duration_min = Number(input.value) || null;
    savePannes();
  });

  const retirer = el("button", "lien-action", "Retirer des pannes");
  retirer.addEventListener("click", () => {
    hideTagPop();
    togglePanne(id);
  });
  const champ = (label, ...nodes) => {
    const w = el("div", "tag-pop-champ");
    w.append(el("span", "micro muted", label), ...nodes);
    return w;
  };
  tagPop.replaceChildren(head, champ("Décalage", stepper), champ("Remise en service", seg, input), retirer);
  tagPop.hidden = false;
  // placée à droite du panneau, à hauteur du tag (après la mise en page de l'onglet)
  requestAnimationFrame(() => {
    const r = tag.getBoundingClientRect();
    const panel = tag.closest(".panneau")?.getBoundingClientRect() ?? r;
    tagPop.style.left = `${panel.right + 8}px`;
    tagPop.style.top = `${Math.max(8, Math.min(r.top - 8, window.innerHeight - tagPop.offsetHeight - 8))}px`;
  });
}

// Onglet Liens : graphe amont/aval du site sélectionné (1 niveau), puis ses liens avec
// leur origine et leur règle. Seuls les nœuds et liens du modèle sont montrés.
const DEPS_SLOTS = 4; // nœuds par rang ; au-delà, regroupés par type
function buildDependances(id, links, allById) {
  const box = el("div", "deps");
  const head = el("div", "row");
  head.append(el("h2", "section", "Dépendances"), el("span", "micro muted", siteName(id)));
  box.append(head);
  if (!links) {
    box.append(el("p", "micro muted", "Liens pas encore estimés : cascadelab liens"));
    return box;
  }
  const actives = new Set(SIM?.links ?? []);
  const up = links.list.filter((l) => l.properties.target === id);
  const down = links.list.filter((l) => l.properties.source === id);
  const cells = links.served.filter((l) => l.properties.source === id);
  const down2 = (other) => SIM && isDown(SIM.sites[other]);

  // entrées → nœuds : un par site s'il y a la place, sinon par type (+ « autres »)
  const nodes = (entries, slots) => {
    const one = (ls, label, sub, onClick) => ({
      ls,
      label,
      sub,
      onClick,
      active: ls.some((l) => actives.has(l.id)),
      estime: ls.some((l) => l.properties.origin !== "donnee"),
      panne: ls.some((l) => down2(l.other)),
    });
    if (entries.length <= slots)
      return entries.map((l) => one([l], siteName(l.other), kindLabel(links.kinds.get(l.other) ?? "?"), () => focusSite(l.other)));
    const byKind = new Map();
    for (const l of entries) {
      const k = links.kinds.get(l.other) ?? "?";
      if (!byKind.has(k)) byKind.set(k, []);
      byKind.get(k).push(l);
    }
    const groups = [...byKind].sort((a, b) => b[1].length - a[1].length);
    const kept = groups.length <= slots ? groups : groups.slice(0, slots - 1);
    const rest = groups.slice(kept.length).flatMap(([, ls]) => ls);
    const out = kept.map(([k, ls]) =>
      ls.length === 1
        ? one(ls, siteName(ls[0].other), kindLabel(k), () => focusSite(ls[0].other))
        : one(ls, `${fmt(ls.length)} ${kindLabel(k, ls.length)} ›`, groupOf({ kind: k }).label.toLowerCase(), null),
    );
    if (rest.length) out.push(one(rest, `${fmt(rest.length)} autres ›`, "plusieurs types", null));
    return out;
  };
  const withOther = (ls, side) => ls.map((l) => ({ ...l, id: l.id, properties: l.properties, other: l.properties[side] }));
  const amont = nodes(withOther(up, "source"), DEPS_SLOTS);
  const avalNodes = nodes(withOther(down, "target"), cells.length ? DEPS_SLOTS - 1 : DEPS_SLOTS);
  if (cells.length) {
    const h = habitants(cells.map((l) => hectareOf.get(l.properties.target)));
    avalNodes.push({
      ls: cells,
      label: h.text,
      sub: "population",
      onClick: () => focusCells(cells.map((l) => l.properties.target)),
      active: cells.some((l) => actives.has(l.id)),
      estime: true,
      panne: cells.some((l) => down2(l.properties.target)),
    });
  }

  const graphe = el("div", "deps-graphe");
  const noms = el("div", "deps-noms");
  noms.hidden = true;
  const rang = (list) => {
    const r = el("div", "deps-rang");
    for (const n of list) {
      const b = el("button", `deps-noeud${n.panne ? " panne" : ""}`);
      b.append(el("span", "deps-nom", n.label), el("span", "micro muted", n.sub));
      b.title = n.label.replace(" ›", "");
      b.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (n.onClick) return n.onClick();
        // groupe : la liste de ses sites sous le graphe
        noms.replaceChildren(el("p", "micro muted", n.label.replace(" ›", "")), ...n.ls.map((l) => siteLink(l.other)));
        noms.hidden = false;
      });
      n.el = b;
      r.append(b);
    }
    return r;
  };
  graphe.append(el("p", "micro muted", "Amont · dépend de"));
  let rAmont;
  if (amont.length) graphe.append((rAmont = rang(amont)));
  else {
    const vide = el("p", "deps-vide micro muted", allById.get(id)?.properties.kind === "substation"
      ? "Aucun lien amont : réseau entre postes non modélisé"
      : "Aucun lien amont dans le modèle");
    graphe.append(vide);
  }
  const centre = el("div", "deps-rang");
  const c = el("div", `deps-noeud centre`);
  const sim = SIM?.sites?.[id];
  c.append(
    el("span", "deps-nom", siteName(id)),
    el("span", "micro", `${groupOf(allById.get(id)?.properties ?? {}).label.toLowerCase()}${sim?.p > 0 ? ` · ${MODES[sim.mode] ?? sim.mode}` : ""}`),
  );
  centre.append(c);
  graphe.append(centre, el("p", "micro muted", "Aval · alimente"));
  let rAval;
  if (avalNodes.length) graphe.append((rAval = rang(avalNodes)));
  else graphe.append(el("p", "deps-vide micro muted", "Aucun site en aval"));

  // traits : amont → site → aval, en coudes ; pointillé = estimé, orange = activé
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.classList.add("deps-traits");
  graphe.prepend(svg);
  const draw = () => {
    const g = graphe.getBoundingClientRect();
    if (!g.width) return;
    const R = (e) => {
      const r = e.getBoundingClientRect();
      return { x: r.left - g.left + r.width / 2, top: r.top - g.top, bottom: r.bottom - g.top };
    };
    const cc = R(c);
    let d = [];
    const path = (pts, n) => {
      const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
      p.setAttribute("d", "M" + pts.map((q) => q.join(" ")).join(" L"));
      p.setAttribute("class", `${n.active ? "active" : ""} ${n.estime ? "estime" : ""}`.trim());
      d.push(p);
    };
    if (rAmont) {
      const bus = cc.top - 12;
      for (const n of amont) {
        const a = R(n.el);
        path([[a.x, a.bottom], [a.x, bus], [cc.x, bus], [cc.x, cc.top]], n);
      }
    }
    if (rAval) {
      const bus = R(rAval).top - 4;
      for (const n of avalNodes) {
        const a = R(n.el);
        path([[cc.x, cc.bottom], [cc.x, bus], [a.x, bus], [a.x, a.top]], n);
      }
    }
    svg.replaceChildren(...d);
  };
  new ResizeObserver(draw).observe(graphe);
  box.append(graphe, noms);

  const leg = el("div", "deps-legende micro muted");
  for (const [cls, label] of [["", "donnée"], ["estime", "estimé · règle"], ["active estime", "activé (simulation)"]]) {
    const s = el("span");
    s.innerHTML = `<svg width="18" height="4"><path d="M0 2 L18 2" class="${cls}"/></svg>`;
    s.append(label);
    leg.append(s);
  }
  box.append(leg);

  // liste des liens du site
  const tous = [...up, ...down];
  const liste = el("div", "deps-liste");
  liste.append(el("p", "fort", `Liens du site · ${fmt(tous.length + (cells.length ? 1 : 0))}`));
  const row = (l) => {
    const r = el("div", "deps-lien");
    const b = el("button", "lien-site", `${siteName(l.properties.source)} → ${siteName(l.properties.target)}`);
    b.title = "Surligner ce lien sur la carte";
    b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      focusLink(l.id);
    });
    const pr = l.properties;
    const origin = (ORIGINS[pr.origin] ?? ORIGINS.estime).label;
    r.append(b, el("span", "micro muted", [origin, pr.method, pr.reference].filter(Boolean).join(" · ")));
    return r;
  };
  const MAX = 6;
  for (const l of tous.slice(0, MAX)) liste.append(row(l));
  if (tous.length > MAX) {
    const more = el("details", "deps-plus");
    more.append(el("summary", "micro muted", `voir les ${fmt(tous.length - MAX)} autres`), ...tous.slice(MAX).map(row));
    liste.append(more);
  }
  if (cells.length) {
    const r = el("div", "deps-lien");
    r.append(el("span", null, `${siteName(id)} → ${fmt(cells.length)} hectares`), el("span", "micro muted", "estimé · population desservie (OFS)"));
    liste.append(r);
  }
  box.append(liste, el("p", "micro muted", "Clic sur un nœud : sélectionner le site (le graphe se recentre)"));
  return box;
}

// Panneau Couches : une ligne par couche avec un œil à droite (comme des calques),
// les types de sites en retrait sous leur groupe (clic sur la ligne pour déplier).
// Renvoie les clés masquées au lancement (types de sites, population, bâtiments…)
function renderLayers(features, hectares, links, onToggle) {
  const list = $("layers");
  const hidden = [HORS_ZONE];
  for (const group of [...GROUPS, OTHER]) {
    const items = features.filter((f) => groupOf(f.properties) === group);
    if (group === OTHER && items.length === 0) continue;
    const counts = {};
    for (const f of items) if (!outside(f)) counts[f.properties.kind] = (counts[f.properties.kind] ?? 0) + 1;
    const kinds = Object.keys(counts);
    const total = kinds.reduce((n, k) => n + counts[k], 0);
    const desc = kinds.map((k) => `${counts[k]} ${kindLabel(k, counts[k])}`).join(" · ");
    const subs = [];
    const row = layerRow({
      label: group.label,
      count: fmt(total),
      icon: group.icon,
      title: desc || "aucun site dans la zone",
      enabled: total > 0,
      on: SHOWN_AT_START.has(group.id),
      onChange: (on) => {
        for (const sub of subs) sub.setOn(on);
        onToggle(kinds, on);
      },
    });
    list.append(row);
    if (!SHOWN_AT_START.has(group.id)) hidden.push(...kinds);
    if (kinds.length < 2) continue;
    // Sous-couches : une ligne par type de site, repliées sous le groupe
    for (const k of kinds) {
      const sub = layerRow({
        label: capitalize(kindLabel(k, counts[k])),
        count: fmt(counts[k]),
        sub: true,
        on: SHOWN_AT_START.has(group.id),
        onChange: (on) => {
          row.setOn(subs.some((x) => x.on));
          onToggle([k], on);
        },
      });
      sub.hidden = true;
      subs.push(sub);
    }
    row.after(...subs);
    row.setFoldable((open) => {
      for (const sub of subs) sub.hidden = !open;
    });
  }
  const cells = hectares.map((f) => f.properties);
  const hab = habitants(cells);
  POP_ROW = layerRow({
    label: "Population",
    on: false,
    count: cells.length ? `${approx(hab)} hab.` : "",
    icon: ICONS.personne,
    title: cells.length ? hab.title : "pas encore de données de population",
    enabled: cells.length > 0,
    onChange: (on) => onToggle(["population"], on),
  });
  list.append(POP_ROW);
  const nOut = features.filter(outside).length;
  if (nOut)
    list.append(
      layerRow({
        label: "Hors zone",
        count: fmt(nOut),
        icon: ICONS.horsZone,
        title: `${fmt(nOut)} site${nOut > 1 ? "s" : ""} cherché${nOut > 1 ? "s" : ""} autour de la zone`,
        on: false,
        onChange: (on) => onToggle([HORS_ZONE], on),
      }),
    );
  list.append(
    layerRow({
      label: "Bâtiments 3D",
      on: false,
      icon: ICONS.batiment,
      title: "swissBUILDINGS3D (swisstopo) · en vue 3D",
      onChange: (on) => onToggle(["batiments"], on),
    }),
  );
  const n = links?.list.length ?? 0;
  const est = links ? links.list.filter((l) => l.properties.origin !== "donnee").length : 0;
  // liens d'un site regroupé (antennes) : tracés seulement quand le site est sélectionné
  const grouped = new Set(features.filter(isGrouped).map((f) => f.properties.id));
  const atSelection = (links?.list ?? []).filter((l) => grouped.has(l.properties.source) || grouped.has(l.properties.target)).length;
  const always = n - atSelection;
  const linksRow = layerRow({
      label: "Liens",
      count: !n ? "" : always === 0 ? "À la sélection" : fmt(always),
      icon: ICONS.liens,
      title: !links
        ? "pas encore estimés : lancer cascadelab liens"
        : n === 0
          ? "aucun lien"
          : est === n
            ? `${n} liens · tous estimés`
            : `${n} liens · ${est} estimés`,
      enabled: n > 0,
      onChange: (on) => {
        for (const sub of subs) sub.setOn(on);
        onToggle(["liens-panne", "liens-autres"], on);
      },
    });
  if (atSelection)
    linksRow.title += ` · ${fmt(atSelection)} tracés seulement à la sélection d'un site (${always ? "antennes" : "tous"})`;
  list.append(linksRow);
  // Sous-couches (avec une simulation) : liens de la panne seulement, ou les autres
  const subs = [];
  if (SIM && n) {
    for (const [key, label, count] of [
      ["liens-panne", "Liens de la panne", fmt((SIM.links ?? []).filter((lid) => !hectareOf.has(lid.split("->").pop())).length)],
      ["liens-autres", "Autres liens", ""],
    ]) {
      const sub = layerRow({
        label,
        count,
        sub: true,
        onChange: (on) => {
          linksRow.setOn(subs.some((x) => x.on));
          onToggle([key], on);
        },
      });
      sub.hidden = true;
      subs.push(sub);
    }
    linksRow.after(...subs);
    linksRow.setFoldable((open) => {
      for (const sub of subs) sub.hidden = !open;
    });
  }
  hidden.push("population", "batiments");
  return hidden;
}

const EYE_ON =
  '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8Z" fill="none" stroke="currentColor" stroke-width="1.2"/><circle cx="8" cy="8" r="2" fill="currentColor"/></svg>';
const EYE_OFF =
  '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8Z" fill="none" stroke="currentColor" stroke-width="1.2" opacity="0.45"/><path d="M2.5 13.5 13.5 2.5" stroke="currentColor" stroke-width="1.2"/></svg>';

// Une ligne : [›] [icône] libellé · nombre · œil. `row.on` dit si la couche est affichée.
function layerRow({ label, count = "", icon = null, title = "", sub = false, enabled = true, on = true, onChange }) {
  const li = el("li", `couche${sub ? " sous" : ""}`);
  if (title) li.title = title;
  const chev = el("button", "deplier");
  chev.tabIndex = -1;
  chev.setAttribute("aria-hidden", "true");
  const ic = el("span", "couche-icone");
  if (icon) ic.innerHTML = icon;
  const eye = el("button", "oeil");
  eye.setAttribute("aria-label", `Afficher : ${label}`);
  li.append(...(sub ? [] : [chev, ic]), el("span", "couche-nom", label), el("span", "micro muted", count), eye);
  li.setOn = (value) => {
    li.on = value;
    li.classList.toggle("masque", !value);
    eye.innerHTML = value ? EYE_ON : EYE_OFF;
    eye.setAttribute("aria-pressed", String(value));
  };
  li.setOn(enabled && on);
  if (!enabled) {
    li.classList.add("vide");
    eye.disabled = true;
  }
  eye.addEventListener("click", (ev) => {
    ev.stopPropagation();
    li.setOn(!li.on);
    onChange?.(li.on);
  });
  // groupe à sous-couches : clic sur la ligne pour déplier
  li.setFoldable = (onFold) => {
    li.classList.add("pliable");
    chev.textContent = "›";
    chev.tabIndex = 0;
    chev.removeAttribute("aria-hidden");
    chev.setAttribute("aria-label", `Sous-couches : ${label}`);
    chev.setAttribute("aria-expanded", "false");
    li.addEventListener("click", () => {
      const open = chev.getAttribute("aria-expanded") !== "true";
      chev.setAttribute("aria-expanded", String(open));
      onFold(open);
    });
  };
  return li;
}

function renderStates(features) {
  const counts = Object.fromEntries(STATES.map((s) => [s.id, 0]));
  for (const f of features) counts[stateOf(f)]++;
  // une ligne dans la frise : « ● En panne 3 »
  $("states-legend").replaceChildren();
  for (const s of STATES) {
    // point coloré + nombre ; le nom de l'état au survol
    const li = el("li");
    li.title = s.label;
    const dot = el("span", "dot");
    dot.style.background = s.color;
    li.append(dot, el("span", null, fmt(counts[s.id])));
    li.setAttribute("aria-label", `${s.label} : ${counts[s.id]}`);
    $("states-legend").append(li);
  }
}

// Instants de la frise : « +30 min », « +1 h », « +1 h 30 »
const ecart = (min) => {
  const m = Math.round(min);
  if (m < 60) return `+${m} min`;
  const h = Math.floor(m / 60);
  const r = m % 60;
  return r ? `+${h} h ${String(r).padStart(2, "0")}` : `+${h} h`;
};
const instant = (min) => (Math.round(min) === 0 ? "Début (0 min)" : ecart(min));

// Étapes de la simulation : instants où des sites tombent ou sont rétablis. Ce sont
// les instants médians du moteur (simulation.json : t_min, r_min), rien n'est ajouté.
function etapes() {
  const fallen = Object.entries(SIM.sites).filter(([, s]) => s.p > 0);
  const debut = (s) => s.t_min ?? 0;
  const ts = [...new Set(fallen.flatMap(([, s]) => [debut(s), s.r_min]).filter((t) => t != null))];
  // Ordre causal à même minute : pannes de départ d'abord, puis l'aval par profondeur
  // de cascade (parcours en largeur sur les liens activés de la simulation)
  const prof = profondeurs();
  const causal = (a, b) => (prof.get(a) ?? Infinity) - (prof.get(b) ?? Infinity);
  return ts
    .sort((a, b) => a - b)
    .map((t, i) => {
      const falls = fallen.filter(([, s]) => debut(s) === t).map(([id]) => id).sort(causal);
      const back = fallen.filter(([, s]) => s.r_min === t).map(([id]) => id);
      const encore = fallen.some(([, s]) => debut(s) <= t && (s.r_min == null || s.r_min > t));
      const plusTard = fallen.some(([, s]) => debut(s) > t);
      // pannes de départ choisies dans le scénario, éventuellement décalées
      const departs = falls.filter((id) => (SIM.initial ?? []).includes(id)).length;
      const label =
        i === 0 && falls.length
          ? "Début de la panne"
          : falls.length && departs === falls.length
            ? "Panne de départ décalée"
            : falls.length
            ? "Propagation"
            : encore || plusTard
              ? "Rétablissement partiel"
              : "Retour à la normale";
      const foyers = departs > 1 ? ` · ${departs} sites en panne initiale` : "";
      return { t, falls, back, label, quand: (Math.round(t) === 0 ? "0 min" : ecart(t)) + foyers };
    });
}

// Profondeur de chaque site dans la cascade : 0 pour les pannes de départ (scénario ou
// hors service dès le départ), puis +1 à chaque lien activé « source->cible »
function profondeurs() {
  const aval = new Map();
  for (const lid of SIM.links ?? []) {
    const [source, target] = lid.slice(lid.indexOf(":") + 1).split("->");
    if (!aval.has(source)) aval.set(source, []);
    aval.get(source).push(target);
  }
  const departs = Object.entries(SIM.sites).filter(([, s]) => s.mode === "initiale").map(([id]) => id);
  const prof = new Map([...(SIM.initial ?? []), ...departs].map((id) => [id, 0]));
  const file = [...prof.keys()];
  for (let i = 0; i < file.length; i++) {
    for (const c of aval.get(file[i]) ?? []) {
      if (prof.has(c)) continue;
      prof.set(c, prof.get(file[i]) + 1);
      file.push(c);
    }
  }
  return prof;
}

// Sites d'une liste en boutons ; les hectares en un seul bouton « Population · ~X hab. »
function siteButtons(ids) {
  const cells = ids.filter((i) => hectareOf.has(i));
  const out = ids
    .filter((i) => !hectareOf.has(i))
    .sort((a, b) => siteName(a).localeCompare(siteName(b), "fr", { numeric: true }))
    .map((i) => siteLink(i));
  if (cells.length) {
    const h = habitants(cells.map((i) => hectareOf.get(i)));
    const b = el("button", "lien-site", `Population · ${h.text}`);
    b.title = h.title;
    b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      focusCells(cells);
    });
    out.push(b);
  }
  return out;
}

// Infobulle d'un point de la frise : instant et sites concernés (cliquables)
let pop = null;
let popPinned = false;
function showStepPop(dot, step) {
  if (!pop) {
    pop = el("div", "frise-pop");
    pop.setAttribute("role", "dialog");
    document.body.append(pop);
    document.addEventListener("click", (ev) => {
      if (popPinned && !pop.contains(ev.target) && !ev.target.closest(".frise-marque")) hideStepPop(true);
    });
  }
  const parts = [el("p", "fort", `${step.label} — ${step.quand}`)];
  for (const [titre, ids] of [["En panne", step.falls], ["Rétablis", step.back]]) {
    if (!ids.length) continue;
    parts.push(el("p", "micro muted", `${titre} · ${fmt(ids.length)}`));
    const ul = el("ul", "frise-pop-liste");
    for (const b of siteButtons(ids)) {
      const li = el("li");
      li.append(b);
      ul.append(li);
    }
    parts.push(ul);
  }
  pop.replaceChildren(...parts);
  pop.hidden = false;
  const r = dot.getBoundingClientRect();
  pop.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - pop.offsetWidth / 2, window.innerWidth - pop.offsetWidth - 8))}px`;
  pop.style.top = `${r.top - pop.offsetHeight - 12}px`;
}
function hideStepPop(force = false) {
  if (!pop || (popPinned && !force)) return;
  popPinned = false;
  pop.hidden = true;
}

// Frise temporelle : déroule la dernière simulation dans le temps. Elle ne fait que lire
// les instants médians du moteur (t_min : panne, r_min : remise en service) ; elle
// n'ajoute aucun délai.
function renderFrise(onChange) {
  const sites = Object.values(SIM.sites).filter((s) => s.p > 0);
  const instants = sites.flatMap((s) => [s.t_min ?? 0, s.r_min]).filter((t) => t != null);
  const dernier = Math.max(0, ...instants);
  // échelle d'affichage : deux fois le dernier événement, arrondie à l'heure (1 h au moins)
  const fin = Math.max(60, Math.ceil((2 * dernier) / 60) * 60);

  const frise = $("frise");
  const notes = [];
  if (sites.every((s) => (s.t_min ?? 0) === 0)) notes.push("propagation instantanée");
  const sources = [...new Set(Object.values(SIM.durations ?? {}).map((d) => d.source).filter(Boolean))];
  if (sources.length) notes.push(`remise en service : ${sources.map((x) => x.split(",")[0]).join(", ")}`);
  // sources des délais : au survol de la frise (la barre tient sur une ligne)
  frise.title = [notes.join(" · "), ...sources].filter(Boolean).join("\n");

  const range = $("frise-range");
  range.max = String(fin);
  // un point par étape (des sites tombent ou sont rétablis) : survol ou clic pour
  // voir l'instant et la liste des sites ; le clic place aussi la frise à cet instant
  const marks = $("frise-marques");
  for (const step of etapes()) {
    // point coloré selon l'état : des sites tombent (ambre) ou reviennent (vert)
    const dot = el("button", `frise-marque ${step.falls.length ? "chute" : "retour"}`);
    dot.style.left = `${(step.t / fin) * 100}%`;
    dot.setAttribute("aria-label", `${step.label} — ${step.quand}`);
    dot.addEventListener("mouseenter", () => !popPinned && showStepPop(dot, step));
    dot.addEventListener("mouseleave", () => hideStepPop());
    dot.addEventListener("click", (ev) => {
      ev.stopPropagation();
      stop();
      set(step.t);
      showStepPop(dot, step);
      popPinned = true;
    });
    marks.append(dot);
  }

  placerFrise = (t) => {
    stop();
    set(t);
  };
  const set = (t) => {
    T_NOW = Math.min(fin, Math.max(0, Math.round(t)));
    range.value = String(T_NOW);
    range.style.setProperty("--ecoule", `${(T_NOW / fin) * 100}%`);
    const prochain = sites.map((s) => s.r_min).filter((r) => r != null && r > T_NOW);
    const suite = prochain.length
      ? `rétablissement prévu à ${ecart(Math.min(...prochain))}`
      : sites.some(isDown) ? "pas de remise en service dans la simulation" : "tous les sites rétablis";
    // la frise n'affiche que le temps (Figma) ; la suite reste au survol
    $("frise-instant").textContent = `T + ${Math.round(T_NOW) === 0 ? "0 min" : ecart(T_NOW).slice(1)}`;
    $("frise-instant").title = suite;
    range.setAttribute("aria-valuetext", instant(T_NOW));
    onChange();
  };
  range.addEventListener("input", () => {
    stop();
    set(Number(range.value));
  });

  // Lecture : toute l'échelle en 10 s
  const play = $("frise-lecture");
  let raf = null;
  const stop = () => {
    if (raf) cancelAnimationFrame(raf);
    raf = null;
    play.classList.remove("en-lecture");
    play.setAttribute("aria-label", "Lire");
  };
  play.addEventListener("click", () => {
    if (raf) return stop();
    if (T_NOW >= fin) set(0);
    play.classList.add("en-lecture");
    play.setAttribute("aria-label", "Pause");
    let t = T_NOW;
    let last = performance.now();
    const step = (now) => {
      t += ((now - last) / 10_000) * fin;
      last = now;
      set(t);
      if (t >= fin) stop();
      else raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
  });

  frise.hidden = false;
  document.body.classList.add("avec-frise");
  set(0);
}

// Une ligne de la colonne Cascade : point, titre, détail et type en puce.
// `head` : nœuds du titre (noms cliquables). `noms` : liste dépliable sous un compteur
// (« 3 cliniques ›»), chaque nom cliquable.
function cascadeRow({ initiale = false, retour = false, head, detail, puce, noms = null, onRow = null }) {
  const li = el("li", initiale ? "initiale" : retour ? "retour" : "");
  li.append(el("span", "chrono-point"));
  const txt = el("div", "chrono-txt");
  const title = el("div", "chrono-titre");
  title.append(...head);
  const sub = el("span", "chrono-detail micro muted");
  sub.append(...[detail].flat().filter((x) => x != null && x !== ""));
  if (puce) sub.append(el("span", "chip micro", puce));
  txt.append(title, sub);
  if (noms) {
    const [btn, list] = noms;
    txt.append(list);
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      list.hidden = !list.hidden;
      btn.setAttribute("aria-expanded", String(!list.hidden));
    });
  }
  if (onRow) {
    li.classList.add("cliquable");
    li.addEventListener("click", onRow);
  }
  li.append(txt);
  return li;
}

// Compteur dépliable (« 3 cliniques ») et sa liste de boutons
function compteur(text, buttons) {
  const btn = el("button", "chrono-groupe", text);
  btn.setAttribute("aria-expanded", "false");
  const list = el("ul", "chrono-noms micro");
  list.hidden = true;
  for (const b of buttons) {
    const li = el("li");
    li.append(b);
    list.append(li);
  }
  return [btn, list];
}

// Colonne droite « Cascade » (Figma) : chiffres, chronologie par étapes et liens activés
// de la dernière simulation. `deps` : propriétés des liens par identifiant (ou vide).
function renderCascade(features, inside, deps) {
  const byId = new Map(features.map((f) => [f.properties.id, f]));
  const kindOf = (id) => (hectareOf.has(id) ? HECTARE : (byId.get(id)?.properties.kind ?? id));
  const linkParts = (lid) => {
    const [rule, pair] = [lid.slice(0, lid.indexOf(":")), lid.slice(lid.indexOf(":") + 1)];
    const [source, target] = pair.split("->");
    return { lid, rule, source, target, props: deps.get(lid) ?? {} };
  };
  const links = (SIM.links ?? []).map(linkParts);

  const initial = SIM.initial ?? [];
  const origine = $("cascade-origine");
  origine.title = initial.map(siteName).join(", ");
  origine.replaceChildren();
  if (initial.length) {
    initial.slice(0, 2).forEach((id, i) => origine.append(...(i ? [", "] : []), siteLink(id)));
    origine.append(`${initial.length > 2 ? ` +${initial.length - 2}` : ""} · panne de départ`);
  } else origine.textContent = SIM.scenario;

  // Chiffres sur toute la simulation ; « dont N masqués » suit le panneau Couches
  const fallen = Object.entries(SIM.sites).filter(([, s]) => s.p > 0);
  const touched = fallen.map(([id]) => id).filter((id) => byId.has(id) && !outside(byId.get(id)));
  const pa = SIM.people_affected;
  const stats = $("cascade-stats");
  const sitesLabel = el("span", "micro muted", "sites touchés");
  const peopleValue = el("span", "chiffre", pa ? approx({ min: Math.round(pa.min), max: Math.round(pa.max) }) : "–");
  if (pa) peopleValue.title = rangeTitle({ min: Math.round(pa.min), max: Math.round(pa.max) }, "personnes");
  for (const [value, label] of [
    [el("span", "chiffre", `${fmt(touched.length)} / ${fmt(inside.length)}`), sitesLabel],
    [peopleValue, el("span", "micro muted", pa ? "pers. (OFS)" : "personnes")],
    [el("span", "chiffre", fmt(links.length)), el("span", "micro muted", "liens activés")],
  ]) {
    const d = el("div");
    d.append(value, label);
    stats.append(d);
  }
  // patients hospitalisés : comptés à part des habitants (cascadelab/engine/patients.py)
  if (SIM.patients) {
    const t = SIM.patients;
    const plus = t.etablissements_au_plus.length
      ? ` · au plus ${fmt(Math.round(t.au_plus))} de plus (${t.etablissements_au_plus.join(", ")} : plusieurs sites)`
      : "";
    const note = el("p", "micro muted", `Patients hospitalisés touchés : ${fmt(Math.round(t.exact))}${plus}`);
    note.title = `Espérance, patients présents en moyenne (journées de soins ÷ jours de l'année, OFSP${t.annee ? ` ${t.annee}` : ""})`;
    stats.after(note);
  }
  if (SIM.exclus) {
    const n = SIM.exclus.sites;
    const note = el("p", "micro muted", `Calculé sans les couches masquées (${fmt(n)} site${n > 1 ? "s" : ""}${SIM.exclus.couches.includes("population") ? ", population" : ""}${SIM.exclus.couches.includes("liens") ? ", liens" : ""})`);
    stats.after(note);
  }
  afterHiddenChange = () => {
    const masques = touched.filter((id) => HIDDEN.has(siteKey(byId.get(id)))).length;
    sitesLabel.textContent = masques ? `touchés · dont ${fmt(masques)} masqués` : "sites touchés";
    sitesLabel.title = masques ? "Sites en panne dont la couche est masquée (œil fermé dans Couches)" : "";
  };
  afterHiddenChange();

  // Chronologie : un en-tête par étape ; dessous, les sites du même type tombés (ou
  // rétablis) au même moment et de la même façon = 1 ligne
  const chrono = $("cascade-chrono");
  for (const step of etapes()) {
    const h = el("li", "chrono-etape");
    h.append(el("span", "fort", step.label), el("span", "micro muted", ` — ${step.quand}`));
    chrono.append(h);
    for (const [ids, retour] of [[step.falls, false], [step.back, true]]) {
      const groups = new Map();
      for (const id of ids) {
        const s = SIM.sites[id];
        const key = [kindOf(id), s.mode, s.p, retour ? "" : s.r_min].join("|");
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(id);
      }
      for (const gids of groups.values()) chrono.append(chronoRow(gids, retour));
    }
  }

  function chronoRow(ids, retour) {
    const s = SIM.sites[ids[0]];
    const kind = kindOf(ids[0]);
    const n = ids.length;
    const suite = !retour && s.p < 1 ? ` · ${pct(s.p)}` : "";
    if (kind === HECTARE) {
      // Population : clic = couche Population, cadrage et surbrillance des hectares
      const h = habitants(ids.map((i) => hectareOf.get(i)));
      const b = el("button", "lien-site", `Population · ${h.text}`);
      b.title = h.title;
      return cascadeRow({
        retour,
        head: [b],
        detail: (retour ? "à nouveau alimentés" : "zones desservies (OFS)") + suite,
        puce: "population",
        onRow: () => focusCells(ids),
      });
    }
    const what = (verbe) => {
      if (n === 1) return { head: [siteLink(ids[0]), ` · ${verbe}`], noms: null };
      const noms = compteur(`${fmt(n)} ${kindLabel(kind, n)}`, ids.map((i) => siteLink(i)));
      return { head: [noms[0], ` · ${verbe}`], noms };
    };
    if (retour) {
      const w = what(n > 1 ? "rétablis" : "rétabli");
      const src = SIM.durations?.[ids[0]]?.source;
      return cascadeRow({ retour, ...w, detail: src ? `durée : ${src.split(",")[0]}` : "ses sources sont rétablies" });
    }
    // d'où vient la panne : sources des liens activés vers ces sites
    const into = links.filter((l) => ids.includes(l.target));
    const sources = [...new Set(into.map((l) => l.source))];
    const types = [...new Set(into.map((l) => l.props.type).filter(Boolean))];
    // « initiale » : panne du scénario, ou site hors service dès le départ (moins de
    // sources que son seuil θ), que le moteur classe aussi en panne initiale
    const initiale = s.mode === "initiale";
    const horsService = initiale && !initial.includes(ids[0]);
    const w = what(horsService ? "hors service dès le départ" : (MODES[s.mode] ?? s.mode));
    let detail;
    if (horsService) detail = "moins de sources que son seuil θ";
    else if (initiale || !sources.length) detail = `scénario ${SIM.scenario}`;
    else
      detail = [
        sources.length === 1 ? siteLink(sources[0]) : `${fmt(sources.length)} sources`,
        ` → ${n === 1 ? siteName(ids[0]) : kindLabel(kind, n)}`,
      ];
    return cascadeRow({
      initiale,
      ...w,
      detail: [detail, suite].flat(),
      puce: initiale ? groupOf(byId.get(ids[0])?.properties ?? {}).label.toLowerCase() : types.join(", "),
    });
  }

  // Liens activés : même source, même type de cible et même règle = 1 ligne ; chaque
  // paire Source → Cible est cliquable (arête surlignée, deux extrémités cadrées)
  const groups = new Map();
  for (const l of links) {
    if (hectareOf.has(l.target)) continue; // hectares : comptés dans la chronologie
    const key = [l.source, kindOf(l.target), l.rule].join("|");
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(l);
  }
  const pairButton = (l, text = `${siteName(l.source)} → ${siteName(l.target)}`) => {
    const b = el("button", "lien-site", text);
    b.title = "Surligner ce lien sur la carte";
    b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      focusLink(l.lid);
    });
    return b;
  };
  const ul = $("cascade-liens");
  for (const ls of groups.values()) {
    const { source, target, props } = ls[0];
    const n = ls.length;
    const t = SIM.sites[target]?.t_min;
    const quand = t == null ? "" : ` · ${Math.round(t) === 0 ? "dès le début" : ecart(t)}`;
    const detail = `${props.origin === "donnee" ? "donnée" : "estimé"}${props.method ? ` · ${props.method}` : ""}${quand}`;
    if (n === 1) {
      ul.append(cascadeRow({ head: [pairButton(ls[0])], detail, puce: props.type }));
      continue;
    }
    const noms = compteur(`${fmt(n)} ${kindLabel(kindOf(target), n)}`, ls.map((l) => pairButton(l, `→ ${siteName(l.target)}`)));
    ul.append(cascadeRow({ head: [siteLink(source), " → ", noms[0]], noms, detail, puce: props.type }));
  }
  if (!groups.size) ul.append(el("li", "micro muted", "Aucun lien entre sites dans cette simulation."));

  $("cascade").hidden = false;
  document.body.classList.add("avec-cascade");
  if (!document.body.classList.contains("droite-ouverte")) document.querySelector(".rail-point").hidden = false;
}

// Onglets Chronologie / Liens / Briefing de la colonne droite. Le Briefing a ses propres
// en-tête et chiffres : ceux de la Cascade sont masqués dans cet onglet.
function setupCascadeTabs() {
  const tabs = [
    [$("vue-chrono"), $("cascade-chrono")],
    [$("vue-liens"), $("cascade-vue-liens")],
    [$("vue-briefing"), $("cascade-briefing")],
    [$("vue-visite"), $("cascade-visite")],
  ];
  for (const [tab] of tabs)
    tab.addEventListener("click", () => {
      for (const [t, panel] of tabs) {
        t.classList.toggle("active", t === tab);
        t.setAttribute("aria-selected", String(t === tab));
        panel.hidden = t !== tab;
      }
      // Briefing et Visite ont leur propre en-tête : celui de la Cascade est masqué
      $("cascade").classList.toggle("vue-briefing", tab === $("vue-briefing") || tab === $("vue-visite"));
      if (tab !== $("vue-visite")) pauseVisite();
      ouvrirPanneau("droite", tab);
    });
}

// Onglet Données : d'où vient chaque couche et chaque lien (maquette Figma « Écran ·
// Données »). Licences recopiées de docs/sources.md, qui les cite.
const SOURCES_LICENCES = {
  osm: ["OpenStreetMap", "ODbL 1.0"],
  ofen: ["OFEN · installations > 36 kV", "citation de la source"],
  ofcom: ["OFCOM · téléphonie mobile", "citation de la source"],
  ofs: ["OFS · STATPOP", "OPEN-BY-ASK"],
  gtfs: ["opentransportdata.swiss · GTFS", "citation de la source"],
};
const dateFr = (d) =>
  d && !Number.isNaN(d.getTime())
    ? d.toLocaleString("fr-CH", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })
    : "–";
// run_id du moteur : « 20261209T082353Z-… » (heure UTC)
const runDate = (id) => {
  const m = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z/.exec(id ?? "");
  return m ? new Date(Date.UTC(m[1], m[2] - 1, m[3], m[4], m[5], m[6])) : null;
};

function donneesRow(list, { title, value, detail, puce, micro }) {
  const li = el("li");
  const head = el("div", "row");
  head.append(el("span", "fort", title), el("span", "petit muted", value));
  li.append(head);
  if (detail || puce) {
    const d = el("div", "donnees-detail petit muted");
    if (detail) d.append(el("span", null, detail));
    if (puce) d.append(el("span", "chip micro", puce));
    li.append(d);
  }
  if (micro) li.append(el("span", "micro muted", micro));
  list.append(li);
}

function renderDonnees({ points, deps, meta, dates, version }) {
  // Sources des sites
  const bySource = new Map();
  for (const f of points) {
    const src = f.properties.source ?? "inconnue";
    if (!bySource.has(src)) bySource.set(src, []);
    bySource.get(src).push(f);
  }
  const ul = $("donnees-sources");
  const order = [...Object.keys(SOURCES_LICENCES), ...[...bySource.keys()].filter((k) => !(k in SOURCES_LICENCES))];
  let nSources = 0;
  for (const src of order) {
    const fs = bySource.get(src);
    if (!fs) continue;
    nSources++;
    const [title, licence] = SOURCES_LICENCES[src] ?? [src, null];
    const cells = fs.filter((f) => f.properties.kind === HECTARE).length;
    const sites = fs.length - cells;
    const out = fs.filter(outside).length;
    const groups = [...new Set(fs.filter((f) => f.properties.kind !== HECTARE).map((f) => groupOf(f.properties).label.toLowerCase()))];
    if (cells) groups.push("population par hectare");
    donneesRow(ul, {
      title,
      value: [sites && `${fmt(sites)} sites`, cells && `${fmt(cells)} hectares`].filter(Boolean).join(" · "),
      detail: capitalize(groups.join(", ")),
      puce: licence,
      micro: out ? `dont ${fmt(out)} hors zone (cherchés autour)` : null,
    });
  }
  // Vérification des hôpitaux OSM par la liste OFSP (attributs ofsp_*)
  const ofsp = points.filter((f) => f.properties.ofsp_statut);
  if (ofsp.length) {
    nSources++;
    const ok = ofsp.filter((f) => f.properties.ofsp_statut === "confirme").length;
    donneesRow(ul, {
      title: "OFSP · chiffres-clés des hôpitaux",
      value: `${fmt(ofsp.length)} vérifiés`,
      detail: `${fmt(ok)} hôpitaux confirmés, ${fmt(ofsp.length - ok)} reclassés en clinique`,
      puce: "BY-ASK",
    });
  }
  // Durées de panne du scénario (CAIDI ElCom)
  const durees = [...new Set(Object.values(SIM?.durations ?? {}).map((d) => d.source).filter(Boolean))];
  for (const src of durees) {
    nSources++;
    donneesRow(ul, { title: src.split(",")[0], value: "durée de panne", detail: src });
  }
  $("donnees-sources-total").textContent = `${nSources} source${nSources > 1 ? "s" : ""}`;

  // Liens par règle
  const all = [...deps.values()];
  const kindsOf = new Map(points.map((f) => [f.properties.id, f.properties.kind]));
  const rules = new Map();
  for (const d of all) {
    if (!rules.has(d.rule)) rules.set(d.rule, []);
    rules.get(d.rule).push(d);
  }
  const estimes = all.filter((d) => d.origin !== "donnee").length;
  const stats = $("donnees-stats");
  for (const [v, l] of [[fmt(all.length), "liens"], [fmt(estimes), "estimés"], [fmt(all.length - estimes), "données"]]) {
    const d = el("div");
    d.append(el("span", "chiffre", v), el("span", "micro muted", l));
    stats.append(d);
  }
  $("donnees-liens-total").textContent = `${fmt(rules.size)} règle${rules.size > 1 ? "s" : ""}`;
  const lu = $("donnees-liens");
  const mostCommon = (xs) => {
    const c = new Map();
    for (const x of xs) c.set(x, (c.get(x) ?? 0) + 1);
    return [...c].sort((a, b) => b[1] - a[1])[0]?.[0];
  };
  for (const [rule, ds] of [...rules].sort((a, b) => b[1].length - a[1].length)) {
    const sk = mostCommon(ds.map((d) => kindsOf.get(d.source)));
    const tk = mostCommon(ds.map((d) => kindsOf.get(d.target)));
    const first = ds.find((d) => !d.repli) ?? ds[0];
    const replis = ds.filter((d) => d.repli).length;
    donneesRow(lu, {
      title: sk && tk ? `${capitalize(kindLabel(sk))} → ${kindLabel(tk)}` : rule,
      value: fmt(ds.length),
      detail: `${first.origin === "donnee" ? "donnée" : "estimé"}${first.method ? ` · ${first.method}` : ""}${replis ? ` · dont ${fmt(replis)} par repli, au-delà du seuil` : ""}`,
      micro: [first.reference, `règle ${rule}`].filter(Boolean).join(" · "),
    });
  }
  if (!rules.size) lu.append(el("li", "micro muted", "Pas encore de liens : lancer cascadelab liens."));

  // Version des données
  const z = meta.zone ?? {};
  const rows = [
    ["Zone", z.name ? (z.radius_m ? `${z.name} · ${fmt(z.radius_m)} m` : z.name) : "–"],
    ["Sites", `cascadelab fetch · ${dateFr(dates.nodes)}`],
    ["Liens", rules.size ? `cascadelab liens · ${dateFr(dates.liens)}` : "–"],
    ["Simulation", SIM ? `${SIM.scenario} · ${dateFr(runDate(SIM.run_id))}` : "–"],
    ["Moteur", SIM ? moteurTexte(SIM) : "–"],
  ];
  $("donnees-version-id").textContent = version ?? "";
  const dl = $("donnees-version");
  for (const [k, v] of rows) {
    const r = el("div", "row petit");
    r.append(el("span", "muted", k), el("span", null, v));
    dl.append(r);
  }
}

// Modes de l'en-tête : Simulation / Données / Cyber range (#cyber dans l'adresse)
function setupModes(onChange) {
  const modes = [...document.querySelectorAll(".topbar .seg[data-mode]")];
  for (const b of modes)
    b.addEventListener("click", () => {
      for (const o of modes) {
        o.classList.toggle("active", o === b);
        if (o === b) o.setAttribute("aria-current", "page");
        else o.removeAttribute("aria-current");
      }
      const mode = b.dataset.mode;
      document.body.classList.toggle("mode-donnees", mode === "donnees");
      document.body.classList.toggle("mode-cyber", mode === "cyber");
      history.replaceState(null, "", mode === "simulation" ? location.pathname + location.search : `#${mode}`);
      onChange(mode === "donnees", mode);
    });
}

// Onglet Scénario : formulaire (type d'événement, site d'origine, durée) puis
// « Lancer », qui demande au serveur local (`cascadelab map`) de lancer le moteur,
// exactement comme `cascadelab simulate`. Le dernier run est résumé dessous.
function renderScenario(features, city, zone) {
  const panel = $("panel-scenario");
  panel.replaceChildren();
  const form = el("form", "scenario-form");
  form.noValidate = true;

  // 1. type d'événement (tuiles : icône + libellé, comme la maquette Figma)
  form.append(el("p", "etape-titre", "1 · Événement initial"));
  const types = el("div", "tuiles");
  const TYPES = [
    { id: "panne", label: "Panne électrique", icon: ICONS_SCENARIO.eclair, hint: "Les sites choisis tombent" },
    { id: "cyber", label: "Cyberattaque", icon: ICONS_SCENARIO.bouclier, off: true, hint: "Lancée depuis l'onglet Cyber range" },
    { id: "local", label: "Événement local", icon: ICONS_SCENARIO.zone, hint: "Tous les sites d'un rayon autour de chaque site choisi" },
  ];
  let type = "panne";
  for (const t of TYPES) {
    const b = el("button", `tuile${t.id === type ? " active" : ""}`);
    b.type = "button";
    b.disabled = !!t.off;
    b.title = t.hint;
    const ic = el("span", "tuile-icone");
    ic.innerHTML = t.icon;
    b.append(ic, el("span", "tuile-libelle", t.label));
    b.addEventListener("click", () => {
      type = t.id;
      for (const x of types.children) x.classList.toggle("active", x === b);
      rayonRow.hidden = type !== "local";
      renderTags();
    });
    types.append(b);
  }
  form.append(types);

  // 2. sites en panne au départ (ou centres de l'événement local) : tags, chacun avec
  // son décalage et sa durée ; liste vide = poste électrique le plus relié
  const origineTitre = el("span", null, "2 · Sites en panne");
  const compte = el("span");
  const etape2 = el("p", "etape-titre etape-ligne");
  etape2.append(origineTitre, compte);
  const pick = el("div", "choix-ligne");
  const pickTxt = el("div");
  pickTxt.append(el("span", "petit", "Sélectionner sur la carte"), el("span", "micro muted", "ou Maj + clic, ou clic droit sur un site"));
  const inter = el("button", "interrupteur");
  inter.type = "button";
  inter.setAttribute("role", "switch");
  inter.addEventListener("click", () => setPick(!PICK));
  pick.append(pickTxt, inter);
  const tags = el("div", "tags-pannes");
  const aide = el("p", "micro muted");
  renderTags = () => {
    inter.setAttribute("aria-checked", String(PICK));
    origineTitre.textContent = type === "local" ? "2 · Centres de l'événement" : "2 · Sites en panne";
    compte.textContent = PANNES.length ? `${PANNES.length} site${PANNES.length > 1 ? "s" : ""}` : "auto";
    tags.replaceChildren();
    tags.hidden = !PANNES.length;
    for (const p of PANNES) {
      const t = el("button", "tag-panne");
      t.type = "button";
      t.dataset.id = p.id;
      t.title = "Décalage et durée de ce site";
      t.append(el("span", "point"), el("span", "nom", siteName(p.id)), el("span", "muted", decalage(p.at_min)));
      if (p.duration_min != null) t.append(el("span", "muted", `· ${duree(p.duration_min)}`));
      const x = el("span", "retirer", "×");
      x.title = "Retirer des pannes";
      x.addEventListener("click", (ev) => {
        ev.stopPropagation();
        hideTagPop();
        togglePanne(p.id);
      });
      t.append(x);
      t.addEventListener("click", (ev) => {
        ev.stopPropagation();
        openTagPop(p.id);
      });
      tags.append(t);
    }
    aide.textContent =
      type === "local"
        ? "Liste vide : poste électrique le plus relié (auto). Chaque site est le centre d'un événement local."
        : "Liste vide : poste électrique le plus relié (auto). Clic sur un tag : décalage et durée.";
  };
  form.append(etape2, pick, tags, aide);

  // rayon de l'événement local
  const rayonRow = el("label", "champ-ligne");
  const rayon = el("input", "champ");
  Object.assign(rayon, { type: "number", min: 10, max: 5000, step: 10, value: 150 });
  rayonRow.append(el("span", "", "Rayon (m)"), rayon);
  rayonRow.hidden = true;
  form.append(rayonRow);

  // 3. durée par défaut et tirages : deux listes côte à côte
  const liste = (titre, options, valeur, aideTxt) => {
    const w = el("label", "champ-liste");
    const sel = el("select", "champ");
    for (const [v, t] of options) sel.append(new Option(t, v));
    sel.value = String(valeur);
    if (aideTxt) sel.title = aideTxt;
    w.append(el("span", "etape-titre", titre), sel);
    return [w, sel];
  };
  const [dureeW, dureeIn] = liste(
    "3 · Durée par défaut",
    [["", "ElCom (défaut)"], ...[15, 30, 60, 120, 240, 480, 1440].map((m) => [m, duree(m)])],
    "",
    "ElCom (2024) : 56 min pour un poste électrique, sinon pas de durée publiée. Un tag peut avoir sa propre durée.",
  );
  const n0 = [100, 1000, 10000].includes(SIM?.n_runs) ? SIM.n_runs : 1000;
  const [tiragesW, tirages] = liste("Tirages", [100, 1000, 10000].map((n) => [n, fmt(n)]), n0, "Nombre de tirages Monte-Carlo");
  const ligne3 = el("div", "champs-2");
  ligne3.append(dureeW, tiragesW);
  form.append(ligne3);

  // 4. moteur : Monte-Carlo (exact, plus lent) ou GNN (prédiction rapide, pannes de sites seulement)
  const [moteurW, moteur] = liste(
    "4 · Moteur",
    [["monte_carlo", "Monte-Carlo"], ["gnn", "GNN (rapide)"]],
    SIM?.model === "gnn" ? "gnn" : "monte_carlo",
    "GNN : entraîné avec « cascadelab gnn entrainer ». Il prédit les sites touchés, sans délai ni retour, et ne prend pas les événements locaux.",
  );
  // le GNN ne tire rien et ne calcule pas de remise en service : durée et tirages masqués
  const syncMoteur = () => {
    ligne3.hidden = moteur.value === "gnn";
  };
  moteur.addEventListener("change", syncMoteur);
  syncMoteur();
  form.append(moteurW);

  // Option (coupée par défaut) : les couches masquées (œil fermé dans Couches) ne
  // comptent plus dans le calcul, ni dans les chiffres, la chronologie et le briefing
  const ignorer = el("div", "choix-ligne");
  const ignorerTxt = el("div");
  const ignorerAide = el("span", "micro muted");
  ignorerTxt.append(el("span", "petit", "Ignorer les couches masquées"), ignorerAide);
  const ignorerInter = el("button", "interrupteur");
  ignorerInter.type = "button";
  ignorerInter.setAttribute("role", "switch");
  ignorerInter.setAttribute("aria-label", "Ignorer les couches masquées dans le calcul");
  const ignorerOn = () => ignorerInter.getAttribute("aria-checked") === "true";
  ignorerInter.setAttribute("aria-checked", String(localStorage.getItem(IGNORER_KEY) === "1"));
  ignorerInter.addEventListener("click", () => {
    ignorerInter.setAttribute("aria-checked", String(!ignorerOn()));
    localStorage.setItem(IGNORER_KEY, ignorerOn() ? "1" : "0");
    afterHiddenScenario();
  });
  ignorer.append(ignorerTxt, ignorerInter);
  form.append(ignorer);
  // clés envoyées au moteur : types de sites, hors_zone, population ; « liens » si
  // toute la couche Liens est masquée (bâtiments 3D : affichage seulement)
  const clesMasquees = () => {
    const cles = [...HIDDEN].filter((k) => k !== "batiments" && !k.startsWith("liens-"));
    if (HIDDEN.has("liens-panne") && HIDDEN.has("liens-autres")) cles.push("liens");
    return cles;
  };
  afterHiddenScenario = () => {
    const n = features.filter((f) => HIDDEN.has(siteKey(f))).length;
    const extra = [HIDDEN.has("population") && "population", clesMasquees().includes("liens") && "liens"].filter(Boolean);
    const quoi = [`${fmt(n)} site${n > 1 ? "s" : ""}`, ...extra].join(", ");
    ignorerAide.textContent = ignorerOn() ? `Hors du calcul : ${quoi}` : `Coupé : tout compte (${quoi} masqués)`;
    ignorerAide.title = "Couches à l'œil fermé dans l'onglet Couches. Le site d'origine doit rester affiché.";
  };

  // Réinitialiser · Lancer la simulation
  const actions = el("div", "actions-2");
  const reset = el("button", "bouton-secondaire", "Réinitialiser");
  reset.type = "button";
  reset.addEventListener("click", () => {
    hideTagPop();
    PANNES = [];
    savePannes();
    if (PICK) setPick(false);
    dureeIn.value = "";
    tirages.value = "1000";
    moteur.value = "monte_carlo";
    syncMoteur();
    rayon.value = 150;
    types.querySelector(".tuile")?.click();
  });
  const lancer = el("button", "bouton-lancer", "Lancer la simulation");
  lancer.type = "submit";
  actions.append(reset, lancer);
  const msg = el("p", "micro muted scenario-msg");
  form.append(actions, msg);

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const defaut = dureeIn.value ? Number(dureeIn.value) : null;
    // un site par tag (décalage, durée propre sinon celle par défaut) ; aucun : le plus relié
    const cibles = PANNES.length
      ? PANNES.map((p) => ({ select: { id: p.id }, at_min: p.at_min ?? 0, d: p.duration_min ?? defaut }))
      : [{ select: { layer: "energie", kind: "substation", pick: "most_connected" }, at_min: 0, d: defaut }];
    const avecDuree = (c) => (c.d ? { duration_min: c.d } : {});
    const body = { n_runs: Number(tirages.value) || 1000, seed: 42, horizon_min: 1440, model: moteur.value };
    if (ignorerOn()) body.exclure = clesMasquees();
    if (type === "panne") {
      body.name = "carte-panne";
      body.failures = cibles.map((c) => ({ select: c.select, at_min: c.at_min, cause: "panne", ...avecDuree(c) }));
    } else {
      body.name = "carte-evenement-local";
      const radius_m = Number(rayon.value) || 150;
      body.events = cibles.map((c) => ({
        kind: "evenement-local",
        center: { select: c.select },
        radius_m,
        at_min: c.at_min,
        ...avecDuree(c),
      }));
    }
    lancer.disabled = true;
    lancer.classList.add("en-cours");
    msg.textContent = "Calcul en cours…";
    try {
      const res = await fetch("/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...body, city, zone }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.erreur ?? `erreur ${res.status}`);
      sessionStorage.setItem("cascadelab-onglet", "scenario");
      // au rechargement : fondu, Chronologie ouverte, la frise déroule la cascade
      sessionStorage.setItem("cascadelab-lancement", "1");
      document.body.classList.add("sortie");
      setTimeout(() => location.reload(), 200);
    } catch (e) {
      lancer.disabled = false;
      lancer.classList.remove("en-cours");
      msg.textContent =
        e instanceof TypeError
          ? "Serveur injoignable : ouvrir la carte avec « cascadelab map »."
          : `Impossible de lancer : ${e.message}`;
    }
  });
  panel.append(form);
  renderTags();

}

function setupTabs() {
  const tabs = [
    [$("tab-scenario"), $("panel-scenario")],
    [$("tab-couches"), $("panel-couches")],
    [$("tab-ville"), $("panel-ville")],
  ];
  for (const [tab] of tabs)
    tab.addEventListener("click", () => {
      for (const [t, panel] of tabs) {
        const on = t === tab;
        t.classList.toggle("active", on);
        t.setAttribute("aria-selected", String(on));
        panel.hidden = !on;
      }
      ouvrirPanneau("gauche", tab);
    });
}

// Rails : chaque colonne se replie en une barre d'icônes (Figma « Carte agrandie ·
// panneaux repliables en rail »). Un panneau ouvert par côté ; re-clic ou × : replié.
// L'onglet ouvert est gardé d'une visite à l'autre (localStorage).
const RAIL_CLE = "cascadelab-panneaux";
function ouvrirPanneau(cote, tab) {
  const body = document.body;
  if (tab) {
    body.classList.add(`${cote}-ouverte`);
    const col = cote === "gauche" ? document.querySelector(".col-left") : $("cascade");
    col.querySelector(".panneau-titre").textContent = tab.textContent.trim();
    if (cote === "droite") document.querySelector(".rail-point").hidden = true;
  } else {
    body.classList.remove(`${cote}-ouverte`);
    if (cote === "droite") pauseVisite();
  }
  const rail = document.querySelector(`.rail-${cote === "gauche" ? "gauche" : "droit"}`);
  for (const b of rail.querySelectorAll("button"))
    b.classList.toggle("active", !!tab && b.dataset.onglet === tab.id);
  const etat = JSON.parse(localStorage.getItem(RAIL_CLE) ?? "{}");
  etat[cote] = tab?.id ?? null;
  localStorage.setItem(RAIL_CLE, JSON.stringify(etat));
}

function setupRails() {
  for (const b of document.querySelectorAll(".rail button")) {
    const cote = b.closest(".rail-gauche") ? "gauche" : "droite";
    b.addEventListener("click", () => {
      if (b.classList.contains("active")) ouvrirPanneau(cote, null);
      else $(b.dataset.onglet).click();
    });
  }
  for (const b of document.querySelectorAll("[data-fermer]"))
    b.addEventListener("click", () => ouvrirPanneau(b.dataset.fermer, null));
  // les boutons Briefing et Visite du rail suivent leur onglet (Briefing montré par
  // briefing.js s'il y a un briefing ; Visite seulement avec une simulation)
  $("vue-visite").hidden = !SIM;
  for (const id of ["vue-briefing", "vue-visite"]) {
    const tab = $(id);
    const suivre = () => {
      document.querySelector(`.rail [data-onglet="${id}"]`).hidden = tab.hidden;
    };
    new MutationObserver(suivre).observe(tab, { attributes: true, attributeFilter: ["hidden"] });
    suivre();
  }
  // panneaux ouverts à la dernière visite
  const etat = JSON.parse(localStorage.getItem(RAIL_CLE) ?? "{}");
  if (etat.gauche) $(etat.gauche)?.click();
  if (etat.droite && !$(etat.droite)?.hidden && !$("cascade").hidden) $(etat.droite).click();
}

async function main() {
  const params = new URLSearchParams(location.search);
  const city = params.get("city") ?? "lausanne";
  const zone = params.get("zone") ?? "demo";
  if (!SLUG.test(city) || !SLUG.test(zone)) {
    showError("Paramètres de ville ou de zone invalides.");
    return;
  }

  let data;
  const dates = {}; // dates des fichiers (en-tête Last-Modified du serveur local)
  try {
    const res = await fetch(`/data/processed/${city}/${zone}/nodes.geojson`);
    if (!res.ok) throw new Error(String(res.status));
    dates.nodes = new Date(res.headers.get("Last-Modified"));
    data = await res.json();
  } catch {
    const cmd = el("code", null, `cascadelab fetch --city ${city} --zone ${zone}`);
    const cmd2 = el("code", null, `cascadelab map --city ${city}`);
    showError("Pas encore de données pour cette zone. Lancer ", cmd, " puis ", cmd2, ".");
    return;
  }

  const points = (data.features ?? []).filter((f) => f.geometry?.type === "Point");
  const features = points.filter((f) => f.properties.kind !== HECTARE);
  const hectares = points.filter((f) => f.properties.kind === HECTARE);
  hectareOf = new Map(hectares.map((f) => [f.properties.id, f.properties]));
  NAMES = buildNames(features);
  // Fichier écrit avant les noms par quartier : les sites sans nom n'affichent que leur identifiant
  if (features.length && !features.some((f) => f.properties.code)) {
    const cmd = el("code", null, `cascadelab fetch --city ${city} --zone ${zone}`);
    showError("Données d'avant les noms par quartier : relancer ", cmd, ", puis liens, build et simulate.");
  }
  allKinds = new Map(features.map((f) => [f.properties.id, f.properties.kind]));
  try {
    PANNES = (JSON.parse(sessionStorage.getItem(PANNES_KEY)) ?? []).filter((p) => allKinds.has(p?.id));
  } catch {
    PANNES = [];
  }
  $("choix-fin").addEventListener("click", () => setPick(false));
  setupCascadeTabs();

  // Liens estimés : facultatifs, la carte marche sans
  let links = null;
  try {
    const res = await fetch(`/data/processed/${city}/${zone}/dependencies.geojson`);
    if (res.ok) {
      dates.liens = new Date(res.headers.get("Last-Modified"));
      const ld = await res.json();
      const all = (ld.features ?? []).filter((l) => l.geometry?.type === "LineString");
      const toCell = (l) => hectareOf.has(l.properties.target);
      links = {
        list: all.filter((l) => !toCell(l)),
        // liens poste → hectare : pas dessinés, résumés en habitants dans la fiche
        served: all.filter(toCell),
        // groupe (Énergie, Santé, Secours…) de chaque site, pour masquer ses liens avec lui
        keys: new Map(features.map((f) => [f.properties.id, siteKey(f)])),
        sources: new Map(features.map((f) => [f.properties.id, f.properties.source])),
        kinds: new Map(features.map((f) => [f.properties.id, f.properties.kind])),
      };
    }
  } catch {
    /* pas de liens : la fiche indique la commande à lancer */
  }
  // Dernière simulation (`cascadelab simulate`) : facultative
  try {
    const res = await fetch(`/data/processed/${city}/${zone}/simulation.json`);
    if (res.ok) SIM = await res.json();
  } catch {
    /* pas de simulation : état initial */
  }
  const meta = data.metadata ?? {};
  const z = meta.zone ?? {};
  $("city").textContent = meta.city_name ?? capitalize(city);
  // ville entière : la zone porte le nom de la ville, inutile de le répéter
  if (z.name && z.name !== $("city").textContent) {
    $("zone").textContent = z.radius_m ? `${z.name} · ${fmt(z.radius_m)} m` : z.name;
    $("zone").hidden = false;
  }
  const inside = features.filter((f) => !outside(f));
  $("totals").textContent = `${inside.length} sites`;
  renderStates(inside);
  setupTabs();
  renderScenario(features, city, zone);
  if (sessionStorage.getItem("cascadelab-onglet") === "scenario") {
    sessionStorage.removeItem("cascadelab-onglet");
    $("tab-scenario").click();
  }
  const deps = new Map([...(links?.list ?? []), ...(links?.served ?? [])].map((l) => [l.id, l.properties]));
  if (SIM) {
    PADDING.right = 20 + 320 + 16 + 44 + 40; // colonne Cascade à droite
    renderCascade(features, inside, deps);
    const byIdAll = new Map(features.map((f) => [f.properties.id, f]));
    const kindOf = (id) => byIdAll.get(id)?.properties.kind ?? (hectareOf.has(id) ? HECTARE : "?");
    initBriefing(city, zone, SIM, {
      nom: siteName,
      kind: kindOf,
      kindLabel,
      icone: (id) => (byIdAll.has(id) ? groupOf(byIdAll.get(id).properties) : OTHER).icon,
      estHectare: (id) => hectareOf.has(id) || id.startsWith("ofs:"),
      etapes,
      fmt,
      approx,
      ecart,
      surligner: (ids) => surligner(ids),
      site: (id) => focusSite(id),
      instant: (t) => placerFrise(t),
    });
  } else {
    // pas encore de simulation pour cette ville : la barre de droite reste là, avec un
    // mot qui dit comment en lancer une (onglet Liens utilisable pour les dépendances)
    const col = $("cascade");
    col.classList.add("sans-simulation");
    col.hidden = false;
    document.body.classList.add("avec-cascade");
    PADDING.right = 20 + 44 + 40;
    const vide = el("li", "micro muted vide-simulation");
    const lien = el("button", "lien-site", "Scénario");
    lien.type = "button";
    lien.addEventListener("click", () => $("tab-scenario").click());
    vide.append(
      "Pas encore de simulation pour cette ville. Choisis une panne dans l'onglet ",
      lien,
      " puis « Lancer », ou lance ",
      el("code", null, `cascadelab simulate scenarios\\exemple-panne-poste.yaml --city ${city} --zone ${zone}`),
      "."
    );
    $("cascade-chrono").replaceChildren(vide);
  }
  let version = null;
  try {
    const res = await fetch(`/data/processed/${city}/${zone}/graph/version.txt`);
    if (res.ok) version = (await res.text()).trim();
  } catch {
    /* graphe pas encore construit */
  }
  renderDonnees({ points, deps, meta, dates, version });
  let afterMode = () => {};
  const cyberMode = await initCyber(city, zone, SIM?.run_id, {
    nom: (id) => siteName(id),
    voir: (id) => focusSite(id),
  });
  setupModes((donnees, mode) => {
    cyberMode(mode);
    afterMode(donnees);
  });
  // Frise : à chaque instant, l'état des sites (et la carte, branchée plus bas)
  let afterTime = () => {};
  if (SIM) {
    PADDING.bottom = 20 + 112 + 40; // la frise occupe le bas de l'écran
    renderFrise(() => {
      renderStates(inside);
      afterTime();
    });
  }

  // Le panneau Couches s'affiche même si la carte ne peut pas démarrer
  const markers = [];
  let afterToggle = () => {};
  // Afficher ou masquer des couches (œil du panneau, ou couche montrée le temps d'une
  // sélection : `tempKeys`, remasquées quand la fiche se ferme)
  const tempKeys = new Set();
  const setKeys = (keys, on) => {
    for (const m of markers) if (keys.includes(m.key)) m.root.classList.toggle("hidden", !on);
    afterToggle(keys, on);
    afterHiddenChange();
    afterHiddenScenario();
  };
  const hiddenAtStart = renderLayers(features, hectares, links, (keys, on) => {
    for (const k of keys) tempKeys.delete(k); // choix de la personne : plus temporaire
    setKeys(keys, on);
  });
  HIDDEN = new Set(hiddenAtStart);
  afterHiddenChange();
  afterHiddenScenario();

  if (!hasWebGL2()) {
    showWebGLHelp();
    return;
  }
  // Forme de la zone : cercle du quartier de démo, ou contour de la commune (OSM)
  const shape = zoneShape(z);
  const outlineCoords = shape ? shape.geometry.coordinates.flat(2) : [];
  // cadrer la zone et ses sites (les sites hors zone sont cachés au départ)
  const coords = [...outlineCoords, ...inside.map((f) => f.geometry.coordinates)];
  let map;
  try {
    map = new maplibregl.Map({
      container: "map",
      style: STYLE_URL,
      attributionControl: false,
      bounds: coords.length ? boundsOf(coords) : undefined,
      fitBoundsOptions: { padding: PADDING },
    });
  } catch (err) {
    if (/webgl/i.test(String(err?.message))) showWebGLHelp();
    else showError(`La carte n'a pas pu démarrer : ${err?.message ?? err}`);
    return;
  }
  map.on("style.load", () => tintBasemap(map));
  let linksOn = true;
  let selectedId = null; // site dont la fiche est ouverte
  // Population : un point par hectare (centre de la case), pondéré par ses habitants,
  // dessiné en carte de chaleur. Rendu seulement : les chiffres viennent des hectares.
  const maxHab = Math.max(1, ...hectares.map((f) => Number(f.properties.habitants) || 0));
  const popData = () => ({
    type: "FeatureCollection",
    features: hectares.map((f) => ({
      type: "Feature",
      geometry: f.geometry,
      properties: {
        id: f.properties.id,
        // plancher de 0,3 : les hectares peu peuplés restent dans la nappe (rendu seulement)
        w: 0.3 + (0.7 * (Number(f.properties.habitants) || 0)) / maxHab,
        touche: isDown(SIM?.sites?.[f.properties.id]),
      },
    })),
  });
  // Palettes (charte) : ambre pour les hectares touchés, bleu acier sans simulation
  const ramp = (rgb) => [
    "interpolate", ["linear"], ["heatmap-density"],
    0, `rgba(${rgb}, 0)`,
    0.15, `rgba(${rgb}, 0.25)`,
    0.4, `rgba(${rgb}, 0.5)`,
    0.7, `rgba(${rgb}, 0.7)`,
    1, `rgba(${rgb}, 0.9)`,
  ];
  const AMBRE = ramp("215, 162, 82");
  const ACIER = ramp("147, 177, 194");
  const GRAPHITE = ramp("66, 66, 66");
  const grouped = features.filter(isGrouped);
  const groupedIds = new Set(grouped.map((f) => f.properties.id));
  // Un lien est masqué dès qu'un de ses deux sites l'est (sous-couche décochée)
  const hiddenKeys = HIDDEN;
  // liens de la cascade dont la cible est en panne à l'instant de la frise
  const cascadeNow = () => (SIM?.links ?? []).filter((lid) => isDown(SIM.sites[lid.split("->").pop()]));
  let cascadeIds = ["literal", cascadeNow()];
  const linkFilter = (kind) => {
    const hidden = ["literal", [...hiddenKeys]];
    const which =
      kind === "cascade"
        ? ["in", ["get", "lid"], cascadeIds]
        : [kind === "donnee" ? "==" : "!=", ["get", "origin"], "donnee"];
    const sel = selectedId ?? "";
    // liens d'un groupe regroupé (antennes) : seulement ceux du site sélectionné
    const shown =
      kind === "cascade"
        ? true
        : ["any", ["!", ["get", "a_la_selection"]], ["==", ["get", "source"], sel], ["==", ["get", "target"], sel]];
    return [
      "all",
      which,
      shown,
      ["!", ["in", ["get", "source_key"], hidden]],
      ["!", ["in", ["get", "target_key"], hidden]],
    ];
  };
  const updateLinkFilters = () => {
    if (map.getLayer("liens-estimes")) map.setFilter("liens-estimes", linkFilter("estime"));
    if (map.getLayer("liens-donnees")) map.setFilter("liens-donnees", linkFilter("donnee"));
    if (map.getLayer("liens-cascade")) map.setFilter("liens-cascade", linkFilter("cascade"));
    const sel = selectedId ?? "";
    if (map.getLayer("liens-selection"))
      // seulement vers des sites affichés : pas de liens vers une couche masquée (antennes…)
      map.setFilter("liens-selection", [
        "all",
        ["any", ["==", ["get", "source"], sel], ["==", ["get", "target"], sel]],
        ["!", ["in", ["get", "source_key"], ["literal", [...hiddenKeys]]]],
        ["!", ["in", ["get", "target_key"], ["literal", [...hiddenKeys]]]],
      ]);
  };
  // sous-couches de Liens : ceux de la panne (orange) et les autres
  let linksPanne = true;
  const setLinksVisible = () => {
    for (const id of ["liens-estimes", "liens-donnees"])
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", linksOn ? "visible" : "none");
    const panne = linksPanne && !document.body.classList.contains("mode-donnees");
    if (map.getLayer("liens-cascade")) map.setLayoutProperty("liens-cascade", "visibility", panne ? "visible" : "none");
  };
  map.on("load", () => {
    // La zone d'abord : une erreur sur les liens ne doit pas la faire disparaître
    if (shape) {
      try {
        map.addSource("zone", { type: "geojson", data: shape });
        map.addLayer({ id: "zone-fond", type: "fill", source: "zone", paint: { "fill-color": "#ffffff", "fill-opacity": 0.12 } });
        map.addLayer({
          id: "zone-contour",
          type: "line",
          source: "zone",
          paint: { "line-color": "#424242", "line-opacity": 0.5, "line-width": 1.5, "line-dasharray": [3, 3] },
        });
      } catch (err) {
        console.error("CascadeLab : contour de la zone non affiché", err);
      }
    } else {
      console.warn("CascadeLab : pas d'infos de zone dans nodes.geojson (relancer cascadelab fetch --offline)");
    }
    // Population : carte de chaleur des hectares (touchés seulement pendant une simulation)
    if (hectares.length) {
      map.addSource("population", { type: "geojson", data: popData() });
      // rayon ≈ 300 m quel que soit le zoom (≈ 0,42 m/px au zoom 18 à Lausanne) : les
      // points espacés de 100 m se fondent en une nappe continue (choix d'affichage)
      const paint = (color, opacity) => ({
        "heatmap-weight": ["get", "w"],
        "heatmap-radius": ["interpolate", ["exponential", 2], ["zoom"], 10, 3, 18, 720],
        "heatmap-intensity": 2.5,
        "heatmap-color": color,
        "heatmap-opacity": opacity,
      });
      map.addLayer({
        id: "population",
        type: "heatmap",
        source: "population",
        filter: SIM ? ["get", "touche"] : ["==", 1, 1],
        layout: { visibility: hiddenKeys.has("population") ? "none" : "visible" },
        paint: paint(SIM ? AMBRE : ACIER, 0.9),
      });
      // visite guidée : hectares déjà revenus pendant la visite, en vert
      map.addLayer({
        id: "population-retour",
        type: "heatmap",
        source: "population",
        filter: ["in", ["get", "id"], ["literal", []]],
        // masqué tant qu'il est vide : une carte de chaleur coûte une passe de rendu
        // sur tout l'écran même sans aucun point
        layout: { visibility: "none" },
        paint: paint(ramp("171, 229, 167"), 0.8),
      });
      // hectares mis en avant (chronologie, fiche d'un poste)
      map.addLayer({
        id: "population-surligne",
        type: "heatmap",
        source: "population",
        filter: ["in", ["get", "id"], ["literal", []]],
        layout: { visibility: "none" },
        paint: paint(GRAPHITE, 0.2),
      });
    }
    if (links) {
      try {
        const withGroups = links.list.map((l) => ({
        ...l,
        properties: {
          ...l.properties,
          lid: l.id,
          source_key: links.keys.get(l.properties.source) ?? "",
          target_key: links.keys.get(l.properties.target) ?? "",
          a_la_selection: groupedIds.has(l.properties.source) || groupedIds.has(l.properties.target),
        },
      }));
      map.addSource("liens", { type: "geojson", data: { type: "FeatureCollection", features: withGroups } });
        // pointillés = estimé, trait plein = donnée
        map.addLayer({
          id: "liens-estimes",
          type: "line",
          source: "liens",
          filter: linkFilter("estime"),
          paint: { "line-color": "#424242", "line-opacity": 0.45, "line-width": 1.2, "line-dasharray": [2, 2] },
        });
        map.addLayer({
          id: "liens-donnees",
          type: "line",
          source: "liens",
          filter: linkFilter("donnee"),
          paint: { "line-color": "#424242", "line-opacity": 0.6, "line-width": 1.5 },
        });
        // liens qui ont transmis la panne dans la dernière simulation
        map.addLayer({
          id: "liens-cascade",
          type: "line",
          source: "liens",
          filter: linkFilter("cascade"),
          paint: { "line-color": "#d7a252", "line-opacity": 0.9, "line-width": 2.5 },
        });
        // liens du site sélectionné (amont et aval), et lien choisi dans « Liens activés »
        map.addLayer({
          id: "liens-selection",
          type: "line",
          source: "liens",
          filter: ["in", ["get", "lid"], ["literal", []]],
          paint: { "line-color": "#424242", "line-opacity": 0.85, "line-width": 2 },
        });
        map.addLayer({
          id: "lien-surligne",
          type: "line",
          source: "liens",
          filter: ["in", ["get", "lid"], ["literal", []]],
          paint: { "line-color": "#424242", "line-width": 4 },
        });
        // visite guidée : liens qui mènent aux sites de l'étape, lueur floue + tirets qui
        // avancent de la source vers la cible (ambre : propagation, vert : rétablissement)
        const visiteFiltre = ["in", ["get", "lid"], ["literal", []]];
        // liens des étapes passées : couleur gardée, sans animation
        map.addLayer({
          id: "liens-visite-passe",
          type: "line",
          source: "liens",
          filter: visiteFiltre,
          paint: { "line-color": "#d7a252", "line-width": 2, "line-opacity": 0.7 },
        });
        map.addLayer({
          id: "liens-visite-lueur",
          type: "line",
          source: "liens",
          filter: visiteFiltre,
          layout: { "line-cap": "round" },
          paint: { "line-color": "#d7a252", "line-width": 6, "line-blur": 4, "line-opacity": 0.4 },
        });
        map.addLayer({
          id: "liens-visite",
          type: "line",
          source: "liens",
          filter: visiteFiltre,
          paint: { "line-color": "#d7a252", "line-width": 2.5, "line-dasharray": [0, 4, 3] },
        });
        setLinksVisible();
      } catch (err) {
        console.error("CascadeLab : liens non affichés", err);
      }
    }
  });
  // Vue d'ensemble (étiquettes masquées, repères en points simples) : seulement quand on
  // voit 20 % plus large que le contour de la ville (choix de la personne), soit un zoom
  // inférieur de log2(1,2) à celui où le contour remplit l'écran. Sans contour : zoom 13,5.
  let seuilLoin = 13.5;
  const calculerSeuil = () => {
    if (!outlineCoords.length) return;
    const cam = map.cameraForBounds(boundsOf(outlineCoords), { padding: 0 });
    if (cam?.zoom != null) seuilLoin = cam.zoom - Math.log2(1.2);
  };
  calculerSeuil();
  map.on("resize", () => {
    calculerSeuil();
    farZoom();
  });
  const farZoom = () => map.getContainer().classList.toggle("map-far", map.getZoom() < seuilLoin);
  map.on("zoom", farZoom);
  map.once("idle", farZoom);
  $("zoom-in").addEventListener("click", () => map.zoomIn());
  $("zoom-out").addEventListener("click", () => map.zoomOut());

  // Vue 2D / 3D (relief + bâtiments swissBUILDINGS3D, voir ville3d.js) et boussole
  let is3d = false;
  let buildingsOn = !hiddenKeys.has("batiments");
  const show3dError = (err) => showError(`La vue 3D n'a pas pu démarrer : ${err?.message ?? err}`);
  const set3d = (on) => {
    is3d = on;
    $("vue-2d").classList.toggle("active", !on);
    $("vue-3d").classList.toggle("active", on);
    $("vue-2d").setAttribute("aria-pressed", String(!on));
    $("vue-3d").setAttribute("aria-pressed", String(on));
    map.getContainer().classList.toggle("vue-3d", on);
    $("credits-3d").hidden = !on;
    setView3d(map, on, buildingsOn, show3dError).catch(show3dError);
    majChaleur();
  };
  // En 3D avec les bâtiments, les zones touchées se lisent sur les bâtiments (ambre) :
  // la carte de chaleur de la population est alors masquée (rendu seulement)
  const majChaleur = () => {
    if (!map.getLayer("population")) return;
    const cachee = hiddenKeys.has("population") || (is3d && buildingsOn && !!SIM);
    map.setLayoutProperty("population", "visibility", cachee ? "none" : "visible");
    map.setLayoutProperty("population-retour", "visibility", cachee || !nRevenus ? "none" : "visible");
  };
  let nRevenus = 0; // hectares de population-retour (visite guidée)
  $("vue-2d").addEventListener("click", () => set3d(false));
  $("vue-3d").addEventListener("click", () => set3d(true));
  $("boussole").addEventListener("click", () => map.easeTo({ bearing: 0 }));
  map.on("rotate", () => {
    $("boussole").firstElementChild.style.transform = `rotate(${-map.getBearing()}deg)`;
  });

  // Repères des sites
  let selected = null;
  // Au clic, l'étiquette du site s'ouvre en bulle (maquette Figma « Fiche de site ·
  // 3 variantes discrètes », variante A) ; la fiche complète va dans la colonne de droite.
  let bulle = null; // étiquette ouverte
  // Mises en avant : hectares de population (jusqu'au prochain clic sur la carte) et lien
  let cells = [];
  const setCellFilter = (ids) => {
    if (!map.getLayer("population-surligne")) return;
    map.setFilter("population-surligne", ["in", ["get", "id"], ["literal", ids]]);
    map.setLayoutProperty("population-surligne", "visibility", ids.length ? "visible" : "none");
  };
  const setLinkHighlight = (lid) => {
    if (map.getLayer("lien-surligne")) map.setFilter("lien-surligne", ["in", ["get", "lid"], ["literal", lid ? [lid] : []]]);
  };
  // couches montrées le temps d'une sélection : remasquées ensuite
  const restoreTemp = () => {
    if (!tempKeys.size) return;
    const keys = [...tempKeys];
    tempKeys.clear();
    setKeys(keys, false);
  };
  const showTemp = (f) => {
    const key = f && siteKey(f);
    if (!key || !hiddenKeys.has(key)) return;
    tempKeys.add(key);
    setKeys([key], true);
  };
  const clearAll = () => {
    closeSel();
    cells = [];
    setCellFilter(cells);
    setLinkHighlight(null);
    restoreTemp();
  };
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      if (PICK) setPick(false);
      clearAll();
      hideStepPop(true);
      hideSiteMenu();
      hideTagPop();
    }
  });
  function closeSel() {
    if (selectedId == null && !bulle) return;
    closeBulle();
    hideTip();
    selected?.classList.remove("selected");
    selected = null;
    selectedId = null;
    updateLinkFilters();
    restoreTemp();
    placeLabels();
    showDeps(null, false);
  }
  function closeBulle() {
    if (!bulle) return;
    const label = bulle;
    bulle = null;
    label.classList.remove("ouverte");
    // le reste se replie (transition CSS), puis l'étiquette redevient un simple nom
    setTimeout(() => {
      if (label !== bulle) label.querySelector(".bulle-plus")?.remove();
    }, 260);
  }
  function openBulle(label, f) {
    if (!label) return;
    if (bulle !== label) closeBulle();
    bulle = label;
    label.querySelector(".bulle-plus")?.remove();
    const state = STATES.find((s) => s.id === stateOf(f));
    label.style.setProperty("--etat", state.color);
    const plus = el("span", "bulle-plus");
    plus.append(el("span", "bulle-resume", resumeBulle(f, links)));
    const ouvrir = el("button", "bulle-ouvrir", "›");
    ouvrir.title = "Fiche et dépendances dans la colonne de droite";
    ouvrir.setAttribute("aria-label", `Fiche de ${siteName(f.properties.id)}`);
    plus.append(ouvrir);
    label.append(plus);
    // clic sur la bulle : fiche et dépendances dans la colonne de droite
    label.onclick = (ev) => {
      ev.stopPropagation();
      if (bulle === label) showDeps(f.properties.id, true);
    };
    // laisser le navigateur poser l'état fermé avant d'animer l'ouverture
    label.getBoundingClientRect();
    requestAnimationFrame(() => label.classList.add("ouverte"));
  }
  const allById = new Map(features.map((f) => [f.properties.id, f]));
  const markerOf = new Map(); // id → repère HTML (hors antennes regroupées)
  surligner = (ids) => {
    for (const p of document.querySelectorAll(".pin.surligne")) p.classList.remove("surligne");
    for (const id of ids) pinOf(id)?.classList.add("surligne");
  };
  const pinOf = (id) => markerOf.get(id)?.pin ?? shownGrouped.get(id)?.getElement().querySelector(".pin") ?? null;
  // Visite guidée : jeu de lumière sur les sites de l'étape (ambre quand ils tombent,
  // vert quand ils reviennent) ; leurs couches masquées sont montrées le temps de l'étape,
  // et leurs hectares de population surlignés de la même couleur
  const VERT = ramp("171, 229, 167");
  // tirets qui avancent : suite de motifs de la doc MapLibre (exemple « animer une ligne »)
  const TIRETS = [
    [0, 4, 3], [0.5, 4, 2.5], [1, 4, 2], [1.5, 4, 1.5], [2, 4, 1], [2.5, 4, 0.5], [3, 4, 0],
    [0, 0.5, 3, 3.5], [0, 1, 3, 3], [0, 1.5, 3, 2.5], [0, 2, 3, 2], [0, 2.5, 3, 1.5], [0, 3, 3, 1], [0, 3.5, 3, 0.5],
  ];
  const calme = matchMedia("(prefers-reduced-motion: reduce)");
  let tiretsAnim = 0;
  const liensVers = (ids) => {
    const cibles = new Set(ids);
    return (SIM.links ?? []).filter((lid) => cibles.has(lid.split("->").pop()));
  };
  const bout = (lid) => lid.slice(lid.indexOf(":") + 1).split("->");
  // `cumul` : état de chaque site touché jusqu'à l'étape affichée (« panne » | « retour »)
  const liensVisite = (ids, etat, cumul) => {
    if (!map.getLayer("liens-visite")) return;
    const enCours = new Set(ids);
    // vert seulement si la cible est revenue et que la source n'est plus en panne ;
    // sinon ambre (ex. hôpital revenu par son autre poste, celui-ci encore en panne)
    const vert = (lid) => {
      const [src, tgt] = bout(lid);
      return cumul.get(tgt) === "retour" && cumul.get(src) !== "panne";
    };
    const touches = (SIM.links ?? []).filter((lid) => cumul.has(bout(lid)[1]));
    const lids = touches.filter((lid) => enCours.has(bout(lid)[1]) && (etat !== "retour" || vert(lid)));
    const passes = touches.filter((lid) => !lids.includes(lid));
    map.setFilter("liens-visite-passe", ["in", ["get", "lid"], ["literal", passes]]);
    map.setPaintProperty("liens-visite-passe", "line-color", ["case", ["in", ["get", "lid"], ["literal", passes.filter(vert)]], "#78c873", "#d7a252"]);
    const couleur = etat === "retour" ? "#78c873" : "#d7a252";
    const filtre = ["in", ["get", "lid"], ["literal", lids]];
    for (const id of ["liens-visite-lueur", "liens-visite"]) {
      map.setFilter(id, filtre);
      map.setPaintProperty(id, "line-color", couleur);
    }
    cancelAnimationFrame(tiretsAnim);
    if (!lids.length || calme.matches) {
      map.setPaintProperty("liens-visite", "line-dasharray", [1, 0]);
      return;
    }
    let pas = -1;
    const tourner = (ts) => {
      const n = Math.floor(ts / 60) % TIRETS.length;
      if (n !== pas) map.setPaintProperty("liens-visite", "line-dasharray", TIRETS[(pas = n)]);
      tiretsAnim = requestAnimationFrame(tourner);
    };
    tiretsAnim = requestAnimationFrame(tourner);
  };
  const CLASSES_VISITE = ["visite-panne", "visite-retour", "visite-panne-passe", "visite-retour-passe"];
  const lumiere = (ids, etat, passe = new Map()) => {
    for (const p of document.querySelectorAll(CLASSES_VISITE.map((c) => `.pin.${c}`).join(",")))
      p.classList.remove(...CLASSES_VISITE);
    restoreTemp();
    const cumul = new Map(passe);
    for (const id of ids) cumul.set(id, etat === "retour" ? "retour" : "panne");
    liensVisite(ids, etat, cumul);
    // repères, liens de la panne, population et compteurs suivent les étapes de la visite
    VISITE_BAS = ids.length ? new Set([...cumul].filter(([, e]) => e === "panne").map(([id]) => SIM.sites[id])) : null;
    downNow = null;
    afterTime();
    renderStates(inside);
    const enCours = new Set(ids);
    const sites = ids.filter((id) => !hectareOf.has(id));
    const anciens = [...passe].filter(([id]) => !enCours.has(id) && !hectareOf.has(id));
    for (const id of [...sites, ...anciens.map(([id]) => id)]) showTemp(allById.get(id));
    const classe = etat === "retour" ? "visite-retour" : "visite-panne";
    setTimeout(() => {
      sites.forEach((id) => pinOf(id)?.classList.add(classe));
      anciens.forEach(([id, e]) => pinOf(id)?.classList.add(`visite-${e}-passe`));
    }, 60);
    if (map.getLayer("population-surligne"))
      map.setPaintProperty("population-surligne", "heatmap-color", etat === "retour" ? VERT : AMBRE);
    setCellFilter(ids.filter((id) => hectareOf.has(id)));
    // population : la nappe ambre suit VISITE_BAS (via afterTime), la verte montre les
    // hectares déjà revenus pendant la visite
    const revenus = VISITE_BAS ? [...cumul].filter(([id, x]) => x === "retour" && hectareOf.has(id)).map(([id]) => id) : [];
    if (map.getLayer("population-retour")) {
      map.setFilter("population-retour", ["in", ["get", "id"], ["literal", revenus]]);
      nRevenus = revenus.length;
      majChaleur();
    }
  };
  function select(f) {
    selected?.classList.remove("selected");
    selectedId = f.properties.id;
    selected = pinOf(selectedId);
    selected?.classList.add("selected");
    updateLinkFilters();
    openBulle(selected?.parentElement.querySelector(".pin-label"), f);
    showDeps(f.properties.id, false);
    placeLabels();
  }
  // centre de la partie visible de la carte (entre les panneaux), le site un peu à
  // gauche pour laisser la place à sa fiche
  const offset = () => [(PADDING.left - PADDING.right) / 2 - 60, (PADDING.top - PADDING.bottom) / 2];

  // Clic sur un lieu, depuis n'importe quel panneau : fiche, carte centrée (grappe
  // dégroupée), liens amont et aval tracés, couche montrée si elle était masquée
  focusSite = (id) => {
    const f = allById.get(id);
    if (!f) return;
    hideStepPop(true);
    cells = [];
    setCellFilter(cells);
    setLinkHighlight(null);
    showTemp(f);
    // grappe d'antennes : zoomer au-delà du regroupement pour séparer les repères
    const zoom = Math.max(map.getZoom(), isGrouped(f) ? CLUSTER_MAX_ZOOM + 0.5 : 15);
    map.easeTo({ center: f.geometry.coordinates, zoom, offset: offset() });
    select(f);
  };
  focusLink = (lid) => {
    const l = links?.list.find((x) => x.id === lid);
    if (!l) return;
    closeSel();
    cells = [];
    setCellFilter(cells);
    showTemp(allById.get(l.properties.source));
    showTemp(allById.get(l.properties.target));
    setLinkHighlight(lid);
    map.fitBounds(boundsOf(l.geometry.coordinates), { padding: PADDING, maxZoom: 16 });
  };
  const cellCoords = new Map(hectares.map((f) => [f.properties.id, f.geometry.coordinates]));
  // `keep` : garder la fiche ouverte (clic depuis la fiche d'un poste)
  focusCells = (ids, keep = false) => {
    if (!ids.length || !map.getSource("population")) return;
    hideStepPop(true);
    if (!keep) closeSel();
    setLinkHighlight(null);
    if (hiddenKeys.has("population")) {
      POP_ROW?.setOn(true);
      setKeys(["population"], true);
    }
    cells = ids;
    setCellFilter(cells);
    map.fitBounds(boundsOf(ids.map((i) => cellCoords.get(i))), { padding: PADDING, maxZoom: 16 });
  };
  highlightCells = (ids) => setCellFilter(ids ?? cells);
  // clic sur la carte (hors repères) : tout fermer ; la population n'est pas cliquable
  map.on("click", clearAll);
  function makeSite(f) {
    const group = groupOf(f.properties);
    const state = stateOf(f);
    const name = siteName(f.properties.id);
    const root = el("div", "site");
    const pin = el("button", `pin ${state === "normal" ? "" : state} ${outside(f) ? "hors-zone" : ""}`.trim());
    pin.setAttribute("aria-label", `${name}, ${kindLabel(f.properties.kind)}`);
    pin.innerHTML = `<span class="halo"></span><span class="dot">${group.icon}</span>`;
    const label = el("span", "pin-label");
    label.append(el("span", "pin-nom", name));
    label.title = name;
    root.append(pin, label);
    pin.addEventListener("click", (ev) => {
      ev.stopPropagation();
      // mode « Sélectionner sur la carte » ou Maj + clic : ajouter ou retirer des pannes
      if (PICK || ev.shiftKey) togglePanne(f.properties.id);
      else select(f);
    });
    // Maj + clic : sans ceci, le zoom par cadre de MapLibre (Maj + glisser) démarre et
    // avale le clic
    pin.addEventListener("mousedown", (ev) => {
      if (ev.shiftKey) ev.stopPropagation();
    });
    pin.addEventListener("contextmenu", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      showSiteMenu(f.properties.id, ev.clientX, ev.clientY);
    });
    setRing(pin, f.properties.id);
    return { root, pin, label };
  }
  for (const f of features.filter((f) => !isGrouped(f))) {
    const { root, pin, label } = makeSite(f);
    root.classList.toggle("hidden", hiddenKeys.has(siteKey(f)));
    const m = { f, key: siteKey(f), rank: labelRank(f.properties.kind), root, pin, label };
    markers.push(m);
    markerOf.set(f.properties.id, m);
    m.marker = new maplibregl.Marker({ element: root, anchor: "center" }).setLngLat(f.geometry.coordinates);
    m.surCarte = false;
  }
  // Seuls les repères affichés et proches de l'écran sont attachés à la carte : MapLibre
  // replace chaque repère attaché à chaque image, même caché (display: none). Marge d'un
  // demi-écran autour de la vue ; mise à jour pendant le mouvement (toutes les 200 ms)
  // et à la fin. Le site sélectionné reste toujours attaché.
  function syncMarkers() {
    const { clientWidth: w, clientHeight: h } = map.getContainer();
    const mx = w / 2, my = h / 2;
    let ajoutes = 0;
    for (const m of markers) {
      let garder = !m.root.classList.contains("hidden");
      if (garder && m.pin !== selected) {
        const p = map.project(m.f.geometry.coordinates);
        garder = p.x > -mx && p.x < w + mx && p.y > -my && p.y < h + my;
      }
      if (garder === m.surCarte) continue;
      m.surCarte = garder;
      if (garder) {
        // étiquette cachée jusqu'au prochain placement sans chevauchement (fin du mouvement)
        if (m.pin !== selected) m.label.classList.add("off");
        m.marker.addTo(map);
        ajoutes++;
      } else m.marker.remove();
    }
    return ajoutes;
  }
  let syncAttente = null;
  map.on("move", () => {
    syncAttente ??= setTimeout(() => {
      syncAttente = null;
      syncMarkers();
    }, 200);
  });
  map.on("moveend", () => {
    clearTimeout(syncAttente);
    syncAttente = null;
    if (syncMarkers()) placeLabels();
  });
  syncMarkers();

  // Antennes : source GeoJSON regroupée par MapLibre ; un repère HTML par groupe ou par
  // antenne seule, recalculé quand la carte bouge (exemple « HTML clusters » de MapLibre).
  const byId = new Map(grouped.map((f) => [f.properties.id, f]));
  const groupedData = () => ({
    type: "FeatureCollection",
    features: grouped
      .filter((f) => !hiddenKeys.has(siteKey(f)))
      .map((f) => ({
        type: "Feature",
        geometry: f.geometry,
        properties: { id: f.properties.id, panne: stateOf(f) === "normal" ? 0 : 1 },
      })),
  });
  const shownGrouped = new Map(); // clé → marqueur affiché
  function clusterSite(props, coords) {
    const n = props.point_count;
    const root = el("div", "site en-groupe");
    const pin = el("button", `pin groupe ${props.panne ? "panne" : ""}`.trim());
    const what = `${fmt(n)} ${kindLabel("antenna", n)}`;
    pin.setAttribute("aria-label", `${what}, zoomer pour les séparer`);
    pin.title = what;
    pin.innerHTML = `<span class="halo"></span><span class="dot compte">${fmt(n)}</span>`;
    root.append(pin);
    pin.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      const zoom = await map.getSource("groupes").getClusterExpansionZoom(props.cluster_id);
      map.easeTo({ center: coords, zoom });
    });
    return root;
  }
  function updateGrouped() {
    if (!map.getSource("groupes") || !map.isSourceLoaded("groupes")) return;
    const seen = new Set();
    for (const g of map.querySourceFeatures("groupes")) {
      const p = g.properties;
      const key = p.cluster ? `c${p.cluster_id}` : p.id;
      if (seen.has(key)) continue;
      seen.add(key);
      if (shownGrouped.has(key)) continue;
      const coords = g.geometry.coordinates;
      let root;
      if (p.cluster) root = clusterSite(p, coords);
      else {
        const f = byId.get(p.id);
        if (!f) continue;
        const site = makeSite(f);
        site.label.classList.add("off"); // nom au survol seulement
        site.root.classList.add("en-groupe");
        site.root.dataset.id = p.id;
        if (selectedId === p.id) {
          site.pin.classList.add("selected");
          selected = site.pin;
          openBulle(site.label, f);
        }
        root = site.root;
      }
      shownGrouped.set(key, new maplibregl.Marker({ element: root, anchor: "center" }).setLngLat(coords).addTo(map));
    }
    for (const [key, marker] of shownGrouped) {
      if (seen.has(key)) continue;
      marker.remove();
      shownGrouped.delete(key);
    }
  }
  if (grouped.length) {
    map.on("load", () => {
      map.addSource("groupes", {
        type: "geojson",
        data: groupedData(),
        cluster: true,
        clusterRadius: CLUSTER_RADIUS_PX,
        clusterMaxZoom: CLUSTER_MAX_ZOOM,
        clusterProperties: { panne: ["max", ["get", "panne"]] },
      });
      // calque invisible : MapLibre ne calcule les groupes que pour une source utilisée
      map.addLayer({ id: "groupes", type: "circle", source: "groupes", paint: { "circle-opacity": 0, "circle-radius": 1 } });
      // à la fin du mouvement et quand les tuiles de la source arrivent, pas à chaque image
      map.on("moveend", updateGrouped);
      map.on("sourcedata", (e) => {
        if (e.sourceId === "groupes" && e.isSourceLoaded) updateGrouped();
      });
    });
  }

  // Étiquettes sans chevauchement : on garde d'abord le site sélectionné, puis les plus
  // importants (hôpitaux, postes électriques…) ; les autres réapparaissent au survol.
  // Toutes les lectures du DOM d'abord, puis toutes les écritures : alterner les deux
  // forçait le navigateur à recalculer la page des milliers de fois après chaque zoom.
  // Les collisions sont cherchées dans une grille de cases de 100 px, pas contre tout.
  function placeLabels() {
    const visible = markers.filter((m) => m.surCarte && !m.root.classList.contains("hidden"));
    const boxes = new Map(visible.map((m) => [m, { pin: m.pin.getBoundingClientRect(), label: m.label.getBoundingClientRect() }]));
    const CASE = 100;
    const grid = new Map();
    const cases = (r, f) => {
      for (let x = Math.floor((r.left - 2) / CASE); x <= Math.floor((r.right + 2) / CASE); x++)
        for (let y = Math.floor((r.top - 2) / CASE); y <= Math.floor((r.bottom + 2) / CASE); y++) f(`${x},${y}`);
    };
    const take = (r) => cases(r, (k) => (grid.get(k) ?? grid.set(k, []).get(k)).push(r));
    const busy = (r) => {
      let hit = false;
      cases(r, (k) => (hit ||= (grid.get(k) ?? []).some((t) => overlaps(r, t, 2))));
      return hit;
    };
    for (const b of boxes.values()) take(b.pin);
    const order = [...visible].sort((a, b) => (b.pin === selected) - (a.pin === selected) || a.rank - b.rank);
    const off = [];
    for (const m of order) {
      const r = boxes.get(m).label;
      const free = r.width > 0 && !busy(r);
      off.push([m, !free && m.pin !== selected]);
      if (free || m.pin === selected) take(r);
    }
    for (const [m, hide] of off) m.label.classList.toggle("off", hide);
  }
  map.on("zoomend", placeLabels);
  // Variante D (Figma « Repères · variantes sans flou ») : pendant un déplacement ou un
  // zoom, les halos et les panneaux perdent leur flou d'arrière-plan (voir .carte-bouge
  // dans style.css) ;
  // retour au flou 150 ms après la fin, pour ne pas basculer entre deux crans de molette.
  let finMouvement = null;
  map.on("movestart", () => {
    clearTimeout(finMouvement);
    document.body.classList.add("carte-bouge");
  });
  map.on("moveend", () => {
    clearTimeout(finMouvement);
    finMouvement = setTimeout(() => document.body.classList.remove("carte-bouge"), 150);
  });
  map.once("idle", placeLabels);

  // Sites choisis comme pannes de départ : anneaux et décalage sur leurs repères
  afterPannes = () => {
    for (const m of markers) setRing(m.pin, m.f.properties.id);
    for (const marker of shownGrouped.values()) {
      const pin = marker.getElement().querySelector(".pin:not(.groupe)");
      const id = marker.getElement().dataset.id;
      if (pin && id) setRing(pin, id);
    }
  };

  // Onglet Liens : graphe amont/aval du site sélectionné (colonne de droite)
  showDeps = (id, open) => {
    const box = $("cascade-dependances");
    const col = $("cascade");
    box.replaceChildren();
    box.hidden = !id;
    $("cascade-liens").hidden = !!id;
    if (id) box.append(buildFiche(allById.get(id), links), buildDependances(id, links, allById));
    if (!SIM) {
      // sans simulation, la colonne ne sert qu'aux dépendances
      col.classList.add("sans-simulation");
      // sélection effacée, panneau ouvert : retour au message « pas encore de simulation »
      if (!id && document.body.classList.contains("droite-ouverte")) $("vue-chrono").click();
    }
    if (open && id) $("vue-liens").click();
  };

  // Onglet Données : carte sans état de panne (repères neutres en CSS)
  afterMode = (donnees) => {
    setLinksVisible();
    // onglet Données : tous les hectares, sans état de panne
    if (map.getLayer("population")) {
      map.setPaintProperty("population", "heatmap-color", donnees || !SIM ? ACIER : AMBRE);
      map.setFilter("population", donnees || !SIM ? ["==", 1, 1] : ["get", "touche"]);
    }
  };
  // Caméra : vole vers des sites (un seul : gros plan ; plusieurs : tous dans le cadre,
  // en laissant la place des panneaux ouverts). Inclinée et tournée un peu en 3D.
  const coordsDe = (id) => allById.get(id)?.geometry.coordinates ?? cellCoords.get(id);
  const cadrer = (ids, { duree = 2200, tour = 0 } = {}) => {
    const sites = ids.filter((id) => !hectareOf.has(id));
    const pts = (sites.length ? sites : ids).map(coordsDe).filter(Boolean);
    if (!pts.length) return;
    const cam = { duration: duree, pitch: is3d ? 55 : 0, bearing: is3d ? map.getBearing() + tour : 0, essential: true };
    if (pts.length === 1) return map.flyTo({ ...cam, center: pts[0], zoom: 16 });
    const b = new maplibregl.LngLatBounds(pts[0], pts[0]);
    for (const p of pts) b.extend(p);
    const body = document.body.classList;
    const padding = {
      top: 90,
      bottom: 100,
      left: body.contains("gauche-ouverte") ? 400 : 100,
      right: body.contains("droite-ouverte") ? 440 : 120,
    };
    map.fitBounds(b, { ...cam, padding, maxZoom: 16 });
  };

  // Visite guidée : étapes de la frise racontées avec les faits de la simulation
  if (SIM) {
    const kindDe = (id) => (hectareOf.has(id) ? HECTARE : allById.get(id)?.properties.kind ?? "?");
    const tLabel = (t) => `T + ${Math.round(t) === 0 ? "0 min" : ecart(t).slice(1)}`;
    // « 113 antennes, 4 cliniques et 3 postes de police » (hectares à part)
    const liste = (ids) => {
      const parType = new Map();
      for (const id of ids.filter((x) => !hectareOf.has(x))) parType.set(kindDe(id), (parType.get(kindDe(id)) ?? 0) + 1);
      const morceaux = [...parType].sort((a, b) => b[1] - a[1]).map(([k, n]) => `${fmt(n)} ${kindLabel(k, n)}`);
      return morceaux.length > 1 ? `${morceaux.slice(0, -1).join(", ")} et ${morceaux.at(-1)}` : (morceaux[0] ?? "");
    };
    // Étapes de la visite : chaque étape de la frise est découpée dans l'ordre de la
    // propagation (profondeur dans le graphe des liens activés), puis par type de site ;
    // les hectares (population) forment leur propre étape. Les délais publiés étant
    // nuls, tout tombe au même instant : ce découpage montre l'ordre causal du moteur.
    const prof = profondeurs();
    const amont = new Map(); // site → sites dont il dépend (liens activés de la simulation)
    for (const lid of SIM.links ?? []) {
      const [source, target] = lid.slice(lid.indexOf(":") + 1).split("->");
      if (!amont.has(target)) amont.set(target, new Set());
      amont.get(target).add(source);
    }
    const ordreType = Object.keys(KINDS);
    const decouper = (ids) => {
      const parNiveau = new Map();
      for (const id of ids) {
        const d = prof.get(id) ?? Infinity;
        if (!parNiveau.has(d)) parNiveau.set(d, []);
        parNiveau.get(d).push(id);
      }
      const groupes = [];
      for (const d of [...parNiveau.keys()].sort((x, y) => x - y)) {
        const parType = new Map();
        for (const id of parNiveau.get(d)) {
          const k = kindDe(id);
          if (!parType.has(k)) parType.set(k, []);
          parType.get(k).push(id);
        }
        const types = [...parType.keys()].sort((x, y) => ordreType.indexOf(x) - ordreType.indexOf(y));
        for (const k of types) groupes.push({ ids: parType.get(k), niveau: d, kind: k });
      }
      return groupes;
    };
    const etapesVisite = [];
    for (const e of etapes()) {
      for (const g of decouper(e.falls)) etapesVisite.push({ t: e.t, falls: g.ids, back: [], ...g, fin: e.label });
      for (const g of decouper(e.back)) etapesVisite.push({ t: e.t, falls: [], back: g.ids, ...g, fin: e.label });
    }
    // sur une étape de retour, « tout est rétabli » seulement sur la dernière
    const derniere = etapesVisite.at(-1);
    const noms = (ids, max = 3) => {
      const l = [...ids].map(siteName);
      return l.length > max ? `${l.slice(0, max).join(", ")} et ${fmt(l.length - max)} autres` : l.join(", ");
    };
    const recit = (e) => {
      const quand = tLabel(e.t);
      const ids = e.falls.length ? e.falls : e.back;
      const pop = e.kind === HECTARE ? approx(habitants(ids.map((id) => hectareOf.get(id)))) : null;
      const sources = new Set(ids.flatMap((id) => [...(amont.get(id) ?? [])]).filter((x) => !ids.includes(x)));
      if (e.falls.length) {
        const initiaux = ids.filter((id) => (SIM.initial ?? []).includes(id) || SIM.sites[id]?.mode === "initiale");
        if (initiaux.length === ids.length) {
          const aval = Object.keys(SIM.sites).filter((id) => SIM.sites[id].p > 0 && !initiaux.includes(id)).length;
          return {
            quand,
            etat: "depart",
            titre: ids.length === 1 ? `${siteName(ids[0])} tombe en panne` : `${liste(ids)} tombent en panne`,
            texte: `Panne de départ du scénario. ${fmt(aval)} site${aval > 1 ? "s" : ""} et zone${aval > 1 ? "s" : ""} en dépendent par cascade.`,
          };
        }
        return {
          quand,
          etat: "",
          titre: pop ? `${pop} habitants privés de courant` : `${liste(ids)} ${ids.length > 1 ? "tombent" : "tombe"} par cascade`,
          texte: [
            pop ? `${fmt(ids.length)} hectares desservis par les postes en panne (OFS STATPOP).` : "",
            sources.size ? `${ids.length > 1 ? "Dépendent" : "Dépend"} de ${noms(sources)} (liens de la simulation).` : "",
            `Niveau ${e.niveau} de la cascade.`,
          ].filter(Boolean).join(" "),
        };
      }
      const tout = e === derniere && e.fin === "Retour à la normale";
      return {
        quand,
        etat: "retour",
        titre: pop
          ? `${pop} habitants de nouveau alimentés`
          : `${ids.length === 1 ? siteName(ids[0]) : liste(ids)} de nouveau en service`,
        texte: [
          e.niveau === 0 ? "Remise en service après la durée de panne (ElCom ou durée saisie)." : "Leurs sources sont rétablies.",
          tout ? "Plus aucun site en panne dans la simulation." : "",
        ].filter(Boolean).join(" "),
      };
    };
    const visite = initVisite($("cascade-visite"), $("sous-titre"), {
      etapes: etapesVisite,
      recit,
      placer: (t) => placerFrise(t),
      cadrer: (e, i) => cadrer(e.falls.length ? e.falls : e.back, { duree: 2600, tour: i === 0 ? 0 : 18 }),
      surligner: lumiere,
    });
    // quitter l'onglet : visite en pause et lumières éteintes
    pauseVisite = () => {
      visite.pause();
      lumiere([]);
    };
  }

  initVille(city);
  setupRails();
  // juste après « Lancer » : la page apparaît en fondu, la caméra survole la panne de
  // départ puis recule en plan large, et la frise joue la cascade
  if (sessionStorage.getItem("cascadelab-lancement")) {
    sessionStorage.removeItem("cascadelab-lancement");
    document.body.classList.add("lancement");
    if (SIM && !$("frise").hidden) {
      $("vue-chrono").click();
      const touches = Object.keys(SIM.sites).filter((id) => SIM.sites[id].p > 0);
      cadrer(SIM.initial ?? [], { duree: 2000 });
      setTimeout(() => cadrer(touches, { duree: 2500, tour: 20 }), 2300);
      setTimeout(() => $("frise-lecture").click(), 450);
    }
  }
  // mode demandé par l'adresse (#donnees, #cyber) : gardé quand la page se recharge
  document.querySelector(`.topbar .seg[data-mode="${location.hash.slice(1)}"]`)?.click();

  // Frise : repères, antennes, hectares et liens de la cascade suivent l'instant choisi
  let downNow = null; // sites en panne au dernier rafraîchissement
  afterTime = () => {
    const sig = Object.keys(SIM.sites).filter((id) => isDown(SIM.sites[id])).join();
    if (sig === downNow) return; // rien n'a changé à cet instant
    downNow = sig;
    // simulation en cours : repères non touchés atténués (CSS .attenue)
    document.body.classList.toggle("attenue", sig !== "");
    for (const m of markers) m.pin.classList.toggle("panne", stateOf(m.f) === "panne");
    if (map.getSource("population")) map.getSource("population").setData(popData());
    // bâtiments 3D en ambre dans les hectares privés de courant à cet instant
    setZonesTouchees(hectares.filter((f) => isDown(SIM.sites[f.properties.id])).map((f) => f.geometry.coordinates));
    cascadeIds = ["literal", cascadeNow()];
    updateLinkFilters();
    if (map.getSource("groupes")) {
      for (const marker of shownGrouped.values()) marker.remove();
      shownGrouped.clear();
      map.getSource("groupes").setData(groupedData());
    }
  };

  if (SIM) afterTime(); // état de départ (instant 0) : repères hors panne atténués dès l'ouverture
  afterToggle = (keys, on) => {
    const [groupId] = keys;
    if (groupId === "liens-panne" || groupId === "liens-autres") {
      if (keys.includes("liens-panne")) linksPanne = on;
      if (keys.includes("liens-autres")) linksOn = on;
      setLinksVisible();
      return;
    }
    if (groupId === "population") {
      if (on) hiddenKeys.delete("population");
      else hiddenKeys.add("population");
      majChaleur();
      return;
    }
    if (groupId === "batiments") {
      buildingsOn = on;
      if (is3d) setBuildings(map, on, show3dError).catch(show3dError);
      majChaleur();
      return;
    }
    for (const k of keys) {
      if (on) hiddenKeys.delete(k);
      else hiddenKeys.add(k);
    }
    updateLinkFilters();
    if (grouped.some((f) => keys.includes(siteKey(f))) && map.getSource("groupes")) {
      for (const marker of shownGrouped.values()) marker.remove();
      shownGrouped.clear();
      map.getSource("groupes").setData(groupedData());
    }
    if (!on && markers.some((m) => m.pin === selected && keys.includes(m.key))) closeSel();
    syncMarkers();
    placeLabels();
  };
}

main().catch((err) => showError(`Erreur inattendue : ${err?.message ?? err}`));
