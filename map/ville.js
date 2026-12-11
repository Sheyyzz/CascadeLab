// Choix de la ville : onglet « Ville » du panneau de gauche (icône loupe du rail), saisie d'une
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
  const onglet = $("tab-ville");
  const champ = $("ville-q");
  const liste = $("ville-liste");
  const etat = $("ville-etat");
  const detail = $("ville-detail");
  let minuterie = null;

  async function suivre() {
    try {
      const e = await poster("/api/ville/etat");
      if (e.etat === "en cours") {
        const n = (e.etapes ?? []).length || 3;
        const nom = e.nom ? `${e.nom} · ` : "";
        // temps écoulé seulement : la durée d'Overpass est imprévisible
        const s = e.debut ? Math.max(0, Math.round(Date.now() / 1000 - e.debut)) : 0;
        const ecoule = s >= 60 ? `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")}` : `${s} s`;
        etat.textContent = `${nom}étape ${Math.min(e.etape + 1, n)}/${n} : ${e.etapes?.[e.etape] ?? "…"} · ${ecoule}`;
        detail.textContent = e.detail ?? "";
        setTimeout(suivre, 2000);
      } else if (e.etat === "prête") {
        detail.textContent = "";
        etat.textContent = `${e.nom} est prête, ouverture…`;
        ouvrir(e.city, e.zone);
      } else if (e.etat === "erreur") {
        detail.textContent = "";
        champ.disabled = false;
        etat.textContent = `Échec : ${e.message}`;
      }
    } catch (err) {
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
      setTimeout(suivre, 1000);
    } catch (err) {
      champ.disabled = false;
      etat.textContent = `Échec : ${err.message}`;
    }
  }

  async function chercher() {
    if (champ.disabled) return;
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

  // onglet ouvert (rail ou onglet « Ville ») : champ prêt à taper
  onglet.addEventListener("click", () => {
    champ.focus();
    chercher();
  });
  champ.addEventListener("input", () => {
    clearTimeout(minuterie);
    minuterie = setTimeout(chercher, 250);
  });
  // une préparation lancée avant un rechargement : on rouvre l'onglet et on suit
  poster("/api/ville/etat")
    .then((e) => {
      if (e.etat === "en cours") {
        champ.disabled = true;
        onglet.click();
        suivre();
      }
    })
    .catch(() => {});
}
