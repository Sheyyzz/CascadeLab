// CascadeLab · onglet « Visite guidée » (Figma « 3D lisible + Visite guidée ») :
// la frise avance lentement d'une étape à l'autre, la caméra vole vers les sites de
// l'étape et le panneau, avec un sous-titre sur la carte, raconte ce qui se passe.
// Le récit ne reprend que les faits de la simulation (fonction `recit` d'app.js), sans IA.

const PAUSE_MS = { lent: 8000, normal: 4500 }; // durée d'une étape à l'écran

const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
};

// `etapes` : [{ t, ... }] ; `recit(etape, i)` → { quand, titre, texte } ;
// `placer(t)` : place la frise ; `cadrer(etape, i)` : déplace la caméra ;
// `surligner(ids, etat, passe)` : jeu de lumière sur les sites de l'étape, et couleur
// gardée (Map id → "panne" | "retour") pour ceux des étapes passées.
export function initVisite(panneau, sousTitre, { etapes, recit, placer, cadrer, surligner }) {
  let i = 0;
  let enCours = false;
  let vitesse = "lent";
  let raf = null;
  let minuteur = null;

  panneau.replaceChildren();
  if (!etapes.length) {
    panneau.append(el("p", "micro muted", "Aucune étape à raconter dans cette simulation."));
    return { pause() {} };
  }

  const carte = el("div", "visite-etape");
  const quand = el("p", "micro muted");
  const titre = el("h3", "visite-titre");
  const texte = el("p", "petit");
  carte.append(quand, titre, texte, el("p", "micro muted", "Faits de la simulation · sans IA"));

  const prec = el("button", "visite-bouton", "‹");
  prec.setAttribute("aria-label", "Étape précédente");
  const lecture = el("button", "visite-bouton fort-bouton", "Lancer la visite");
  const suiv = el("button", "visite-bouton", "›");
  suiv.setAttribute("aria-label", "Étape suivante");
  const vit = el("div", "segmented track visite-vitesse");
  const choix = [["lent", "Lent"], ["normal", "Normal"]].map(([v, label]) => {
    const b = el("button", `seg${v === vitesse ? " active" : ""}`, label);
    b.type = "button";
    b.addEventListener("click", () => {
      vitesse = v;
      for (const o of choix) o.classList.toggle("active", o === b);
    });
    return b;
  });
  vit.append(...choix);
  const commandes = el("div", "visite-commandes");
  commandes.append(prec, lecture, suiv, vit);

  const liste = el("ol", "visite-liste");
  const lignes = etapes.map((e, k) => {
    const r = recit(e, k);
    const li = el("li");
    const b = el("button");
    b.type = "button";
    b.append(el("span", "micro muted", r.quand), el("span", null, r.titre));
    b.addEventListener("click", () => aller(k, enCours));
    li.append(el("span", `chrono-point ${r.etat}`), b);
    liste.append(li);
    return li;
  });

  panneau.append(carte, commandes, el("p", "micro muted", "Étapes"), liste);

  const arreterMinuteurs = () => {
    if (raf) cancelAnimationFrame(raf);
    clearTimeout(minuteur);
    raf = null;
    minuteur = null;
  };

  // Montre l'étape k ; avec `jouer`, la frise avance jusqu'à l'étape suivante pendant
  // PAUSE_MS, puis passe à la suite
  function aller(k, jouer, bouger = true) {
    arreterMinuteurs();
    i = Math.max(0, Math.min(etapes.length - 1, k));
    const e = etapes[i];
    const r = recit(e, i);
    quand.textContent = `${r.quand} · étape ${i + 1} sur ${etapes.length}`;
    titre.textContent = r.titre;
    texte.textContent = r.texte;
    lignes.forEach((li, n) => li.classList.toggle("actif", n === i));
    lignes[i].scrollIntoView({ block: "nearest", behavior: "smooth" });
    sousTitre.replaceChildren(el("span", `chrono-point ${r.etat}`), el("span", null, `${r.quand} · ${r.titre}`));
    if (bouger) {
      placer(e.t);
      cadrer(e, i);
      // état laissé par les étapes déjà passées : un site tombé reste ambre, un site
      // revenu reste vert (la dernière étape qui le touche l'emporte)
      const passe = new Map();
      for (const p of etapes.slice(0, i)) {
        for (const id of p.falls) passe.set(id, "panne");
        for (const id of p.back) passe.set(id, "retour");
      }
      surligner(e.falls.length ? e.falls : e.back, r.etat, passe);
    }
    prec.disabled = i === 0;
    suiv.disabled = i === etapes.length - 1;
    if (!jouer) return;
    const duree = PAUSE_MS[vitesse];
    const fin = etapes[i + 1]?.t ?? e.t;
    const debut = performance.now();
    const avancer = (now) => {
      const x = Math.min(1, (now - debut) / duree);
      if (fin > e.t) placer(e.t + (fin - e.t) * x);
      raf = x < 1 ? requestAnimationFrame(avancer) : null;
    };
    raf = requestAnimationFrame(avancer);
    minuteur = setTimeout(() => {
      if (i < etapes.length - 1) aller(i + 1, true);
      else arreter("Rejouer la visite");
    }, duree);
  }

  function arreter(label) {
    arreterMinuteurs();
    enCours = false;
    lecture.textContent = label;
    document.body.classList.remove("en-visite");
  }

  lecture.addEventListener("click", () => {
    if (enCours) return arreter("Reprendre");
    enCours = true;
    lecture.textContent = "Pause";
    document.body.classList.add("en-visite");
    const reprise = lecture.dataset.vu && i < etapes.length - 1 ? i : 0;
    lecture.dataset.vu = "1";
    aller(reprise, true);
  });
  prec.addEventListener("click", () => aller(i - 1, enCours));
  suiv.addEventListener("click", () => aller(i + 1, enCours));

  aller(0, false, false); // affiche la 1re étape sans bouger la carte
  sousTitre.replaceChildren();
  return { pause: () => enCours && arreter("Reprendre") };
}
