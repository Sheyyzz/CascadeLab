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

function ligne(ul, { point, titre, detail, sous }) {
  const li = el("li");
  li.append(el("span", `chrono-point ${point ?? ""}`));
  const txt = el("div", "chrono-txt");
  txt.append(el("div", "chrono-titre", titre));
  if (detail) txt.append(el("span", "chrono-detail micro muted", detail));
  if (sous) txt.append(el("span", "chrono-detail micro muted", sous));
  li.append(txt);
  ul.append(li);
}

function rendre(c) {
  const cibles = $("cyber-cibles");
  cibles.replaceChildren();
  const touchees = c.cibles.filter((x) => x.compromise).length;
  $("cyber-cibles-total").textContent = `${touchees} / ${c.cibles.length} compromises`;
  for (const x of c.cibles) {
    const noeuds = x.noeuds.map((n) => n.name || n.kind).join(", ");
    ligne(cibles, {
      point: x.compromise ? "" : "sain",
      titre: `${x.id} · ${x.compromise ? "compromise" : "saine"}`,
      detail: x.compromise ? `${heure(x.depuis)} · ${x.preuve_source} : ${x.preuve}` : x.machines.join(", "),
      sous: noeuds ? `Graphe : ${noeuds}` : x.message,
    });
  }
  const aut = $("cyber-automates");
  aut.replaceChildren();
  for (const a of c.automates) {
    const ok = a.role === "pompage" ? a.pompe_en_marche : a.disjoncteur_ferme;
    const etat =
      a.role === "pompage"
        ? `${ok ? "pompe en marche" : "pompe arrêtée"} · ${a.debit_l_s} l/s · réservoir ${a.niveau_pct} %`
        : `${ok ? "disjoncteur fermé" : "disjoncteur ouvert"} · ${a.puissance_kw} kW`;
    ligne(aut, { point: ok ? "sain" : "", titre: a.nom, detail: etat });
  }
  if (!c.automates.length) aut.append(el("li", "vide micro muted", "Lab arrêté : cascadelab cyber lab"));

  const etapes = $("cyber-etapes");
  etapes.replaceChildren();
  for (const e of c.attaque)
    ligne(etapes, {
      point: e.statut === "réussie" ? "" : "sain",
      titre: e.etape,
      detail: `${heure(e.horodatage)} · ${e.technique} ${e.technique_nom} · ${e.statut}`,
    });
  if (!c.attaque.length) etapes.append(el("li", "vide micro muted", "Pas d'attaque : cascadelab cyber attaque"));
  $("cyber-etapes-total").textContent = c.attaque.length ? `${c.attaque.length} étapes` : "";

  const alertes = $("cyber-alertes");
  alertes.replaceChildren();
  for (const a of [...c.alertes].reverse())
    ligne(alertes, {
      point: a.severite === "high" ? "" : "sain moyen",
      titre: a.signature,
      detail: `${heure(a.horodatage)} · ${a.source} · ${a.severite} · ${a.machine || "?"}`,
    });
  $("cyber-alertes-total").textContent = `${c.alertes.length} alertes`;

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

export async function initCyber(city, zone, runId) {
  onglets();
  const url = `/data/processed/${city}/${zone}/`;
  let actif = false;
  async function lire() {
    try {
      const res = await fetch(url + "cyber.json", { cache: "no-store" });
      if (res.ok) rendre(await res.json());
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
