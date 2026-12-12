// Onglet « Briefing » de la colonne droite (maquette Figma, variante B : section
// « Briefing complet · onglet de la colonne droite ») : note de crise de la dernière
// simulation. Chiffres clés, schéma de la cascade et déroulé viennent de
// simulation.json ; résumé et rubriques ETHANE de data/processed/<ville>/<zone>/briefing.json,
// écrit par le moteur (sans IA) ou par `cascadelab briefing` / « Rédiger » (LLM local,
// chiffres vérifiés contre les faits). « Exporter » télécharge la note complète.

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const SVG = "http://www.w3.org/2000/svg";
const svg = (tag, attrs) => {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
};

// Rubriques ETHANE (cascadelab/ai/briefing/faits.py), titres courts et icônes
const RUBRIQUES = [
  ["E-lieu", "Lieu", "lieu"],
  ["T", "Type", "type"],
  ["H", "Dangers", "dangers"],
  ["A", "Accès", "acces"],
  ["N", "Personnes", "personnes"],
  ["E-services", "Secours et santé", "secours"],
  ["limites", "Limites", "limites"],
];
const ICONES = {
  lieu: '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M1.5 3.2 5 1.8l4 1.4 3.5-1.4v9L9 12.2l-4-1.4-3.5 1.4Z M5 1.8v9 M9 3.2v9" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round"/></svg>',
  type: '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M8 1 3 8h3.6l-.8 5L11 6H7.4Z" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round"/></svg>',
  dangers: '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M1 7.5h3l1.6-4 2.6 7.5L10 7.5h3" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round" stroke-linecap="round"/></svg>',
  acces: '<svg viewBox="0 0 14 14" aria-hidden="true"><rect x="3.5" y="1.5" width="7" height="8.5" rx="2" fill="none" stroke="currentColor" stroke-width="1.1"/><path d="M5 12.5 6 10h2l1 2.5" fill="none" stroke="currentColor" stroke-width="1.1"/></svg>',
  personnes: '<svg viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="4.2" r="2.3" fill="currentColor"/><path d="M2.5 12.5c0-2.8 2-4.5 4.5-4.5s4.5 1.7 4.5 4.5Z" fill="currentColor"/></svg>',
  secours: '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M5.3 1.5h3.4v3.8h3.8v3.4H8.7v3.8H5.3V8.7H1.5V5.3h3.8Z" fill="currentColor"/></svg>',
  limites: '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M3 1.5h5.5L11 4v8.5H3Z M8.5 1.5V4H11 M5 7h4 M5 9.5h4" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linejoin="round"/></svg>',
};
const LISTE_MAX = 3; // sites cités dans une liste avant de replier le reste
const FAMILLES_MAX = 5; // familles dessinées dans le schéma, le reste sur une ligne

// ctx : fonctions de la carte (app.js) — nom, type et icône d'un site, étapes de la
// simulation, surligner des sites, centrer sur un site, placer la frise à un instant
export async function initBriefing(city, zone, sim, ctx) {
  const url = `/data/processed/${city}/${zone}/briefing.json`;
  let note = null;
  const panneau = $("cascade-briefing");

  async function charger() {
    let b = null;
    try {
      const res = await fetch(url);
      if (res.ok) b = await res.json();
    } catch {
      /* pas de briefing */
    }
    const actuel = b && b.run_id === sim.run_id ? b : null;
    note = actuel?.note ?? null;
    panneau.replaceChildren(
      entete(sim, () => note),
      chiffres(sim, ctx),
      schema(sim, ctx),
      deroule(sim, ctx),
      resume(actuel, rediger),
      rubriques(actuel),
      el("p", "micro muted briefing-source", "Rubriques ETHANE (doctrine JESIP). Faits calculés par le moteur, sans IA. Carte locale : ne pas publier."),
    );
  }

  async function rediger(bouton, etat) {
    bouton.disabled = true;
    etat.textContent = "Rédaction par le LLM local…";
    try {
      const p = new URLSearchParams(location.search);
      const res = await fetch("/api/briefing", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ city: p.get("city"), zone: p.get("zone") }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.erreur ?? `erreur ${res.status}`);
      await charger();
    } catch (e) {
      bouton.disabled = false;
      etat.textContent =
        e instanceof TypeError
          ? "Serveur injoignable : ouvrir la carte avec « cascadelab map »."
          : `Impossible de rédiger : ${e.message}`;
    }
  }

  await charger();
  $("vue-briefing").hidden = false;
}

function entete(sim, getNote) {
  const head = el("div", "row briefing-entete");
  const titre = el("div", "briefing-titre");
  titre.append(el("h2", "fort", sim.scenario ? `Briefing · ${sim.scenario}` : "Briefing"), el("span", "micro muted", `run ${sim.run_id ?? "?"}${sim.data_version ? ` · données ${sim.data_version}` : ""}`));
  const exp = el("button", "bouton-clair");
  exp.type = "button";
  exp.title = "Télécharger la note complète (Markdown)";
  exp.innerHTML =
    '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"><path d="M6 1.5v6M3.5 4 6 1.5 8.5 4M2 8.5v2h8v-2" /></svg>';
  exp.append("Exporter");
  exp.disabled = !getNote();
  exp.addEventListener("click", () => {
    const md = getNote();
    if (!md) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([md], { type: "text/markdown;charset=utf-8" }));
    a.download = `briefing-${sim.run_id}.md`;
    a.click();
    URL.revokeObjectURL(a.href);
  });
  head.append(titre, exp);
  return head;
}

// Sites tombés (hors hectares de population), sites d'origine compris
const tombes = (sim, ctx) => Object.entries(sim.sites).filter(([id, s]) => s.p > 0 && !ctx.estHectare(id));

function chiffres(sim, ctx) {
  const box = el("div", "briefing-chiffres");
  const fallen = tombes(sim, ctx);
  const pa = sim.people_affected;
  const gnn = sim.model === "gnn";
  const retours = fallen.map(([, s]) => s.r_min);
  const retour = !gnn && fallen.length && retours.every((r) => r != null) ? Math.max(...retours) : null;
  const items = [
    [ctx.fmt(fallen.length), "sites en panne", "crise"],
    [pa ? ctx.approx({ min: Math.round(pa.min), max: Math.round(pa.max) }) : "–", "habitants", ""],
    [retour != null ? ctx.ecart(retour).replace(/^\+/, "") : "–", retour != null ? "avant retour" : gnn ? "pas d'instants (GNN)" : "sans retour simulé", ""],
  ];
  for (const [v, l, cls] of items) {
    const d = el("div");
    const lab = el("span", `micro muted point-${cls || "neutre"}`, l);
    d.append(el("span", "briefing-chiffre", v), lab);
    box.append(d);
  }
  if (pa) box.children[1].title = `${ctx.fmt(Math.round(pa.min))} à ${ctx.fmt(Math.round(pa.max))} habitants (OFS STATPOP par hectare)`;
  // patients hospitalisés, à part des habitants ; « ≤ » : établissements sur plusieurs sites
  const pt = sim.patients;
  if (pt) {
    const plus = pt.etablissements_au_plus.length ? ` + ≤ ${ctx.fmt(Math.round(pt.au_plus))}` : "";
    const d = el("div");
    d.append(el("span", "briefing-chiffre", `${ctx.fmt(Math.round(pt.exact))}${plus}`), el("span", "micro muted point-neutre", "patients hosp."));
    d.title = `Patients hospitalisés touchés (espérance, OFSP${pt.annee ? ` ${pt.annee}` : ""})` +
      (plus ? ` ; au plus ${ctx.fmt(Math.round(pt.au_plus))} de plus dans ${pt.etablissements_au_plus.join(", ")} (total non publié par site)` : "");
    box.append(d);
  }
  return box;
}

// Schéma : site(s) d'origine → familles de sites touchés par la cascade
function schema(sim, ctx) {
  const box = el("section", "briefing-bloc");
  const head = el("div", "row");
  head.append(el("h3", "fort", "Cascade"), el("span", "micro muted", "survol : sites surlignés"));
  box.append(head);
  const initial = sim.initial ?? [];
  const touches = tombes(sim, ctx).map(([id]) => id).filter((id) => !initial.includes(id));
  const parKind = new Map();
  for (const id of touches) {
    const k = ctx.kind(id);
    parKind.set(k, [...(parKind.get(k) ?? []), id]);
  }
  let familles = [...parKind.entries()].sort((a, b) => b[1].length - a[1].length);
  if (familles.length > FAMILLES_MAX) {
    const reste = familles.slice(FAMILLES_MAX - 1).flatMap(([, ids]) => ids);
    familles = [...familles.slice(0, FAMILLES_MAX - 1), ["autres", reste]];
  }
  if (!familles.length) {
    box.append(el("p", "micro muted", "Aucun autre site ne tombe par cascade."));
    return box;
  }
  const H = 30; // hauteur d'une ligne
  const h = Math.max(familles.length * H, 80); // place pour le nom sous l'origine
  const haut = (h - familles.length * H) / 2; // familles centrées en hauteur
  const g = el("div", "schema");
  g.style.height = `${h}px`;

  // origine
  const orig = el("button", "schema-origine");
  orig.type = "button";
  const nomOrig = initial.length === 1 ? ctx.nom(initial[0]) : initial.length ? `${initial.length} sites d'origine` : "Événement local";
  orig.innerHTML = `<span class="schema-rond">${initial.length ? ctx.icone(initial[0]) : ""}</span>`;
  orig.append(el("span", "micro schema-nom", nomOrig));
  orig.title = initial.map(ctx.nom).join(", ") || nomOrig;
  orig.style.top = `${h / 2 - 18}px`; // centre du rond = départ des liens
  survol(orig, initial, ctx);

  // liens
  const W = 70;
  const s = svg("svg", { class: "schema-liens", width: W, height: h, viewBox: `0 0 ${W} ${h}`, "aria-hidden": "true" });
  familles.forEach((_, i) => {
    const y = haut + i * H + H / 2;
    s.append(svg("path", { d: `M0 ${h / 2} C ${W / 2} ${h / 2} ${W / 2} ${y} ${W} ${y}` }));
  });

  // familles
  const liste = el("ul", "schema-familles");
  liste.style.paddingTop = `${haut}px`;
  for (const [k, ids] of familles) {
    const li = el("li");
    const b = el("button", "schema-famille");
    b.type = "button";
    b.innerHTML = `<span class="schema-noeud">${k === "autres" ? "" : ctx.icone(ids[0])}</span>`;
    const texte = k === "autres" ? `${ctx.fmt(ids.length)} autres sites` : ids.length === 1 ? ctx.nom(ids[0]) : `${ctx.fmt(ids.length)} ${ctx.kindLabel(k, ids.length)}`;
    b.append(el("span", "petit schema-texte", texte));
    b.title = ids.length === 1 ? "Voir ce site sur la carte" : ids.slice(0, 12).map(ctx.nom).join(", ") + (ids.length > 12 ? "…" : "");
    survol(b, ids, ctx);
    if (ids.length === 1) b.addEventListener("click", () => ctx.site(ids[0]));
    li.append(b);
    liste.append(li);
  }
  g.append(orig, s, liste);
  box.append(g);
  return box;
}

function survol(b, ids, ctx) {
  b.addEventListener("mouseenter", () => ctx.surligner(ids));
  b.addEventListener("mouseleave", () => ctx.surligner([]));
  b.addEventListener("focus", () => ctx.surligner(ids));
  b.addEventListener("blur", () => ctx.surligner([]));
}

// Déroulé : piste en panne (ambre) puis rétablie (vert), un point par étape du moteur ;
// clic sur un point = la frise du bas se place à cet instant
function deroule(sim, ctx) {
  const box = el("section", "briefing-bloc");
  const head = el("div", "row");
  head.append(el("h3", "fort", "Déroulé"), el("span", "micro muted", "clic : place la frise"));
  box.append(head);
  if (sim.model === "gnn") {
    box.append(el("p", "micro muted", "Prédiction du GNN : pas d'instants de panne ni de retour."));
    return box;
  }
  const steps = ctx.etapes();
  if (!steps.length) return box;
  const fallen = tombes(sim, ctx);
  const retours = fallen.map(([, s]) => s.r_min);
  const retour = retours.length && retours.every((r) => r != null) ? Math.max(...retours) : null;
  const dernier = steps[steps.length - 1].t;
  const fin = Math.max(dernier * 1.6, 60);
  const pos = (t) => `${(t / fin) * 100}%`;
  const piste = el("div", "deroule");
  const panne = el("span", "deroule-panne");
  panne.style.width = retour != null ? pos(retour) : "100%";
  piste.append(panne);
  if (retour != null) {
    const ok = el("span", "deroule-retour");
    ok.style.left = pos(retour);
    piste.append(ok);
  }
  steps.forEach((st, i) => {
    const d = el("button", `deroule-point${st.falls.length ? (i === 0 ? " depart" : " panne") : " retour"}`);
    d.type = "button";
    d.style.left = pos(st.t);
    d.title = `${st.label} — ${st.quand}`;
    d.setAttribute("aria-label", d.title);
    d.addEventListener("click", () => ctx.instant(st.t));
    survol(d, [...st.falls, ...st.back].filter((id) => !ctx.estHectare(id)), ctx);
    piste.append(d);
  });
  const legende = el("div", "row micro muted deroule-legende");
  legende.append(el("span", null, `Début · ${ctx.fmt(fallen.length)} sites en panne`));
  if (retour != null) legende.append(el("span", null, `${ctx.ecart(retour)} · tout rétabli`));
  else legende.append(el("span", null, "pas de retour avant la fin"));
  box.append(piste, legende);
  return box;
}

function resume(b, rediger) {
  const box = el("section", "briefing-resume");
  const llm = b?.methode === "llm";
  // texte long (faits recopiés sans IA) : 5 lignes, clic pour tout lire
  const p = el("p", "petit replie", b ? b.texte : "Pas encore de briefing pour cette simulation : « Rédiger » ou cascadelab briefing.");
  p.addEventListener("click", () => p.classList.toggle("replie"));
  box.append(p);
  const pied = el("div", "row micro muted");
  const etat = el("span", null, b ? (llm ? `résumé de ${b.modele} (local) · chiffres vérifiés` : "faits du moteur · sans IA") : "");
  etat.title = llm
    ? "Brouillon à vérifier. Chaque chiffre et code de site a été retrouvé dans les faits du moteur."
    : "Faits recopiés tels quels depuis la simulation. « Rédiger » demande un résumé au LLM local.";
  if (b?.message) etat.textContent = b.message;
  const bouton = el("button", "lien-site micro briefing-rediger", llm ? "Rédiger à nouveau" : "Rédiger avec le LLM local");
  bouton.type = "button";
  bouton.addEventListener("click", () => rediger(bouton, etat));
  pied.append(etat, bouton);
  box.append(pied);
  return box;
}

// Rubriques ETHANE : une ligne (icône, titre, aperçu) qui se déplie sur ses faits
function rubriques(b) {
  const ul = el("ul", "briefing-rubriques");
  if (!b) return ul;
  for (const [cle, titre, icone] of RUBRIQUES) {
    const faits = (b.faits ?? []).filter((f) => f.rubrique === cle).map((f) => f.texte);
    if (!faits.length) continue;
    const li = el("li", "rubrique");
    const tete = el("button", "rubrique-tete");
    tete.type = "button";
    tete.setAttribute("aria-expanded", "false");
    const ic = el("span", "rubrique-icone");
    ic.innerHTML = ICONES[icone];
    tete.append(ic, el("span", "fort", titre), el("span", "micro muted rubrique-apercu", faits[0]), el("span", "rubrique-chevron", "›"));
    const corps = el("ul", "rubrique-faits");
    corps.hidden = true;
    for (const f of faits) corps.append(fait(f));
    tete.addEventListener("click", () => {
      corps.hidden = !corps.hidden;
      tete.setAttribute("aria-expanded", String(!corps.hidden));
      li.classList.toggle("ouverte", !corps.hidden);
    });
    li.append(tete, corps);
    ul.append(li);
  }
  return ul;
}

// Un fait ; une liste de sites (« a ; b ; c ; d ») au-delà de LISTE_MAX est repliée
function fait(texte) {
  const li = el("li", "petit");
  const parts = texte.split(" ; ");
  if (parts.length <= LISTE_MAX) {
    li.textContent = texte;
    return li;
  }
  const debut = parts.slice(0, LISTE_MAX).join(" ; ");
  const reste = parts.slice(LISTE_MAX);
  const plus = el("span", null, " ; " + reste.join(" ; "));
  plus.hidden = true;
  const bouton = el("button", "lien-site micro", ` … ${reste.length} de plus ›`);
  bouton.type = "button";
  bouton.addEventListener("click", () => {
    plus.hidden = false;
    bouton.remove();
  });
  li.append(debut, plus, bouton);
  return li;
}
