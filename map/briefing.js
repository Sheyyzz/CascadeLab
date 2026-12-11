// Zone « Briefing » (maquette Figma, sous la colonne Cascade) : note de crise de la
// dernière simulation. Lit data/processed/<ville>/<zone>/briefing.json, écrit par le
// moteur (résumé sans IA) ou par `cascadelab briefing` / le bouton « Rédiger » (LLM
// local, chiffres vérifiés contre les faits). « Exporter » télécharge la note complète.

const $ = (id) => document.getElementById(id);

export async function initBriefing(city, zone, runId) {
  const box = $("briefing");
  const url = `/data/processed/${city}/${zone}/briefing.json`;
  let note = null;

  async function charger() {
    let b = null;
    try {
      const res = await fetch(url);
      if (res.ok) b = await res.json();
    } catch {
      /* pas de briefing */
    }
    const actuel = b && b.run_id === runId;
    $("briefing-texte").textContent = actuel
      ? b.texte
      : "Pas encore de briefing pour cette simulation : cliquer sur « Rédiger » ou lancer cascadelab briefing.";
    const llm = actuel && b.methode === "llm";
    const sous = $("briefing-sous-titre");
    sous.textContent = llm ? "brouillon généré · à vérifier" : "faits du moteur · sans IA";
    sous.title = llm
      ? `Rédigé par ${b.modele} (Ollama, en local). Chaque chiffre et code de site a été retrouvé dans les faits du moteur.`
      : "Faits recopiés tels quels depuis la simulation. « Rédiger » demande un résumé au LLM local.";
    note = actuel ? b.note : null;
    $("briefing-exporter").disabled = !note;
    $("briefing-rediger").hidden = llm;
    if (actuel && b.message) $("briefing-etat").textContent = b.message;
  }

  $("briefing-exporter").addEventListener("click", () => {
    if (!note) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([note], { type: "text/markdown;charset=utf-8" }));
    a.download = `briefing-${runId}.md`;
    a.click();
    URL.revokeObjectURL(a.href);
  });

  $("briefing-rediger").addEventListener("click", async (ev) => {
    const bouton = ev.currentTarget;
    const etat = $("briefing-etat");
    bouton.disabled = true;
    etat.textContent = "Rédaction par le LLM local…";
    try {
      const res = await fetch("/api/briefing", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.erreur ?? `erreur ${res.status}`);
      etat.textContent = "";
      await charger();
    } catch (e) {
      etat.textContent =
        e instanceof TypeError
          ? "Serveur injoignable : ouvrir la carte avec « cascadelab map »."
          : `Impossible de rédiger : ${e.message}`;
    } finally {
      bouton.disabled = false;
    }
  });

  await charger();
  box.hidden = false;
  document.body.classList.add("avec-briefing");
}
