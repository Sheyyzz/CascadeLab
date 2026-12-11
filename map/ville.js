// Choix de la ville depuis l'en-tête : clic sur le nom de la ville, saisie d'une
// commune suisse (recherche swisstopo), préparation en arrière-plan (fetch, liens,
// build) puis ouverture de la carte de cette ville. Serveur : cascadelab/api/villes.py.

const $ = (id) => document.getElementById(id);

async function poster(chemin, corps = {}) {
  const res = await fetch(chemin, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corps),
  });
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(out.erreur ?? `erreur ${res.status}`);
  return out;
}

function ouvrir(city, zone) {
  location.href = `/map/?city=${encodeURIComponent(city)}&zone=${encodeURIComponent(zone)}`;
}

function ligne(texte, note, action) {
  const li = document.createElement("li");
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = texte;
  if (note) {
    const s = document.createElement("span");
    s.className = "micro muted";
    s.textContent = note;
    b.append(s);
  }
  b.addEventListener("click", action);
  li.append(b);
  return li;
}

export function initVille(cityActuelle) {
  const bouton = $("city");
  const pop = $("ville-pop");
  const champ = $("ville-q");
  const liste = $("ville-liste");
  const etat = $("ville-etat");
  let minuterie = null;
  let suivi = null;

  const fermer = () => {
    if (suivi) return; // préparation en cours : on garde l'avancement visible
    pop.hidden = true;
    bouton.setAttribute("aria-expanded", "false");
  };

  async function suivre() {
    try {
      const e = await poster("/api/ville/etat");
      if (e.etat === "en cours") {
        const n = (e.etapes ?? []).length || 3;
        const nom = e.nom ? `${e.nom} · ` : "";
        etat.textContent = `${nom}étape ${Math.min(e.etape + 1, n)}/${n} : ${e.etapes?.[e.etape] ?? "…"}`;
        suivi = setTimeout(suivre, 2000);
      } else if (e.etat === "prête") {
        etat.textContent = `${e.nom} est prête, ouverture…`;
        ouvrir(e.city, e.zone);
      } else if (e.etat === "erreur") {
        suivi = null;
        champ.disabled = false;
        etat.textContent = `Échec : ${e.message}`;
      } else {
        suivi = null;
      }
    } catch (err) {
      suivi = null;
      champ.disabled = false;
      etat.textContent = `Serveur injoignable (${err.message}). Relancer cascadelab map.`;
    }
  }

  async function preparer(bfs, label) {
    champ.disabled = true;
    liste.replaceChildren();
    etat.textContent = `${label} : préparation (quelques minutes, sites de toute la commune)…`;
    try {
      await poster("/api/ville", { bfs });
      suivi = setTimeout(suivre, 1000);
    } catch (err) {
      champ.disabled = false;
      etat.textContent = `Échec : ${err.message}`;
    }
  }

  async function chercher() {
    try {
      const r = await poster("/api/communes", { texte: champ.value });
      const q = champ.value.trim().toLowerCase();
      const pretes = (r.pretes ?? []).filter(
        (v) => v.city !== cityActuelle && (!q || v.nom.toLowerCase().includes(q)),
      );
      const dejaPretes = new Set(pretes.map((v) => v.nom.toLowerCase()));
      liste.replaceChildren(
        ...pretes.map((v) => ligne(v.nom, "prête", () => ouvrir(v.city, v.zone))),
        ...(r.communes ?? [])
          .filter((c) => !dejaPretes.has(c.label.replace(/ \([A-Z]{2}\)$/, "").toLowerCase()))
          .map((c) => ligne(c.label, "à préparer", () => preparer(c.bfs, c.label))),
      );
      etat.textContent =
        liste.children.length || champ.value.trim().length < 2
          ? ""
          : "Aucune commune suisse trouvée.";
    } catch (err) {
      etat.textContent = err.message;
    }
  }

  bouton.addEventListener("click", (ev) => {
    ev.stopPropagation();
    if (!pop.hidden) return fermer();
    pop.hidden = false;
    bouton.setAttribute("aria-expanded", "true");
    champ.focus();
    chercher();
  });
  champ.addEventListener("input", () => {
    clearTimeout(minuterie);
    minuterie = setTimeout(chercher, 250);
  });
  pop.addEventListener("click", (ev) => ev.stopPropagation());
  document.addEventListener("click", fermer);
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") fermer();
  });
  // une préparation lancée avant un rechargement : on reprend son suivi
  poster("/api/ville/etat")
    .then((e) => {
      if (e.etat === "en cours") {
        pop.hidden = false;
        champ.disabled = true;
        suivre();
      }
    })
    .catch(() => {});
}
