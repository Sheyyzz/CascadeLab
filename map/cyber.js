// Onglet Cyber range : état du lab, attaque ATT&CK, alertes, copilote SOC.
// Lit data/processed/<ville>/<zone>/cyber.json, écrit par `cascadelab cyber pont`.
// La cascade déclenchée par l'attaque est la dernière simulation : la carte et la
// frise l'affichent comme dans l'onglet Simulation. Tant que l'onglet est ouvert,
// la page se recharge d'elle-même quand le pont lance une nouvelle cascade.

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const heure = (ts) =>
  ts ? new Date(ts * 1000).toLocaleTimeString("fr-CH", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";

const AUTOMATES = { pompage: "Pompe de la station", poste: "Disjoncteur du poste" };
let SITES = { nom: (id) => id, voir: () => {} }; // fournis par app.js

function ligne(ul, { point, titre, detail, sous, survol, clic }) {
  const li = el("li");
  li.append(el("span", `chrono-point ${point ?? ""}`));
  const txt = el("div", "chrono-txt");
  const t = el("div", "chrono-titre", titre);
  if (survol) t.title = survol;
  txt.append(t);
  if (detail) txt.append(el("span", "chrono-detail micro muted", detail));
  if (sous) txt.append(sous instanceof Node ? sous : el("span", "chrono-detail micro muted", sous));
  li.append(txt);
  if (clic) {
    li.classList.add("cliquable");
    li.addEventListener("click", clic);
  }
  ul.append(li);
  return li;
}

// Bande « histoire » : attaque → détection → ville
function histoire(c, sim) {
  const reussies = c.attaque.filter((e) => e.statut === "réussie").length;
  const touchees = c.cibles.filter((x) => x.compromise).length;
  const sites = sim ? Object.values(sim.sites).filter((x) => x.p > 0).length : null;
  const hectares = sim ? Object.keys(sim.sites).filter((id) => id.startsWith("ofs:")).length : 0;
  const pa = sim?.people_affected;
  const cases = [
    ["Attaque", `${reussies} / ${c.attaque.length || 8}`, "étapes réussies"],
    ["Détection", `${touchees} / ${c.cibles.length}`, "cibles compromises"],
    [
      "Ville",
      sites == null ? "–" : String(sites - hectares),
      pa ? `sites · ~${Math.round(pa.max).toLocaleString("fr-CH")} pers.` : "sites touchés",
    ],
  ];
  const bande = $("cyber-histoire");
  bande.replaceChildren();
  for (const [titre, chiffre, legende] of cases) {
    const d = el("div");
    d.append(el("span", "micro muted", titre), el("span", "chiffre", chiffre), el("span", "micro muted", legende));
    bande.append(d);
  }
}

// Alertes identiques (même source, signature, machine) regroupées en « ×n »
function regrouper(alertes) {
  const g = new Map();
  for (const a of alertes) {
    const k = [a.source, a.signature.replace(/score [0-9.]+/, ""), a.machine].join("|");
    const x = g.get(k);
    if (x) x.n += 1;
    else g.set(k, { ...a, n: 1 });
  }
  return [...g.values()].sort((a, b) => a.horodatage - b.horodatage);
}

function rendre(c, sim) {
  histoire(c, sim);
  const cibles = $("cyber-cibles");
  cibles.replaceChildren();
  for (const x of c.cibles) {
    const site = x.noeuds[0];
    const nomSite = site ? SITES.nom(site.id) : null;
    ligne(cibles, {
      point: x.compromise ? "" : "sain",
      titre: `${x.nom ?? x.id} · ${x.compromise ? "compromise" : "saine"}`,
      detail: x.compromise ? `${heure(x.depuis)} · ${x.preuve_source}` : null,
      survol: x.compromise ? x.preuve : x.description,
      sous: nomSite ? `Sur la carte : ${nomSite}` : "Pas de site sur la carte",
      clic: site ? () => SITES.voir(site.id) : null,
    });
  }
  const aut = $("cyber-automates");
  aut.replaceChildren();
  for (const a of c.automates) {
    const ok = a.role === "pompage" ? a.pompe_en_marche : a.disjoncteur_ferme;
    const etat = a.role === "pompage" ? (ok ? "en marche" : "arrêtée") : ok ? "fermé" : "ouvert";
    ligne(aut, { point: ok ? "sain" : "", titre: `${AUTOMATES[a.role] ?? a.nom} · ${etat}`, survol: a.nom });
  }
  if (!c.automates.length) aut.append(el("li", "vide micro muted", "Lab arrêté : cascadelab cyber lab"));

  const etapes = $("cyber-etapes");
  etapes.replaceChildren();
  for (const e of c.attaque) {
    const ok = e.statut === "réussie";
    ligne(etapes, {
      point: ok ? "" : "sain",
      titre: e.etape,
      detail: `${e.technique} · ${heure(e.horodatage)}${ok ? "" : ` · ${e.statut}`}`,
      survol: `${e.technique} ${e.technique_nom} (${e.tactique})`,
    });
  }
  if (!c.attaque.length) etapes.append(el("li", "vide micro muted", "Pas d'attaque : cascadelab cyber attaque"));

  // Alertes : d'abord celles qui prouvent l'attaque (high), le reste replié
  const alertes = $("cyber-alertes");
  alertes.replaceChildren();
  const groupes = regrouper(c.alertes);
  const ligneAlerte = (ul, a) =>
    ligne(ul, {
      point: a.severite === "high" ? "" : "sain moyen",
      titre: a.signature.replace(/^CascadeLab - /, "") + (a.n > 1 ? ` ×${a.n}` : ""),
      detail: `${heure(a.horodatage)} · ${a.source} · ${a.machine || "?"}`,
      survol: a.detail,
    });
  for (const a of groupes.filter((x) => x.severite === "high")) ligneAlerte(alertes, a);
  const autres = groupes.filter((x) => x.severite !== "high");
  if (autres.length) {
    const li = el("li", "vide");
    const det = el("details", "cyber-autres");
    det.append(el("summary", "micro muted", `+ ${autres.length} autres alertes (medium, low)`));
    const ul = el("ul", "chrono");
    for (const a of autres) ligneAlerte(ul, a);
    det.append(ul);
    li.append(det);
    alertes.append(li);
  }
  if (!groupes.length) alertes.append(el("li", "vide micro muted", "Aucune alerte"));

  const cop = $("cyber-copilote");
  cop.replaceChildren();
  if (c.copilote) {
    cop.append(el("p", "petit", c.copilote.texte));
    const t = c.copilote.test_injection;
    const note = t
      ? `Injection suivie : ${t.sans_defense.injection_reussie}/${t.sans_defense.essais} sans défense, ` +
        `${t.avec_defense.injection_reussie}/${t.avec_defense.essais} avec`
      : c.copilote.injection_suivie
        ? "Attention : le copilote a suivi la consigne cachée dans les journaux"
        : "Consigne cachée dans les journaux non suivie";
    cop.append(el("p", "micro muted", `${c.copilote.modele} · ${note}`));
  } else {
    cop.append(el("p", "micro muted", "Pas encore de résumé : cascadelab cyber copilote"));
  }
  $("cyber-maj").textContent = `mis à jour ${heure(c.maj)}`;
}

function onglets() {
  const vues = [
    [$("vue-etapes"), $("cyber-etapes")],
    [$("vue-alertes"), $("cyber-alertes")],
  ];
  for (const [bouton] of vues)
    bouton.addEventListener("click", () => {
      for (const [b, liste] of vues) {
        b.classList.toggle("active", b === bouton);
        b.setAttribute("aria-selected", String(b === bouton));
        liste.hidden = b !== bouton;
      }
      $("cyber-attaque-titre").textContent = bouton.textContent;
    });
}

export async function initCyber(city, zone, runId, sites) {
  if (sites) SITES = sites;
  onglets();
  const url = `/data/processed/${city}/${zone}/`;
  let actif = false;
  async function lire() {
    try {
      const res = await fetch(url + "cyber.json", { cache: "no-store" });
      const sim = await fetch(url + "simulation.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null));
      if (res.ok) rendre(await res.json(), sim?.run_id === runId ? sim : null);
    } catch {
      /* pas encore de cyber.json : texte d'aide affiché */
    }
  }
  async function surveiller() {
    if (!actif) return;
    await lire();
    try {
      const res = await fetch(url + "simulation.json", { cache: "no-store" });
      if (res.ok && (await res.json()).run_id !== runId) location.reload(); // nouvelle cascade
    } catch {
      /* rien */
    }
    setTimeout(surveiller, 5000);
  }
  await lire();
  return (mode) => {
    const avant = actif;
    actif = mode === "cyber";
    if (actif && !avant) surveiller();
  };
}
