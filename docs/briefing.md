# IA 2 · LLM de briefing

Transforme la dernière cascade (`simulation.json`) en note de crise. Code :
[`cascadelab/ai/briefing/`](../cascadelab/ai/briefing/). Sortie :
`data/processed/<ville>/<zone>/briefing.json`, affichée dans l'onglet « Briefing » de
la colonne droite de la carte ([`map/briefing.js`](../map/briefing.js), maquette Figma
« Briefing complet », variante B) : chiffres clés, schéma de la cascade (origine →
familles de sites touchés, survol = sites surlignés sur la carte), déroulé (clic = la
frise se place à cet instant), résumé, puis les rubriques ETHANE dépliables, listes de
sites longues repliées. Chiffres, schéma et déroulé viennent de `simulation.json`, sans IA.

Règle du projet : le LLM n'invente aucun chiffre. Il ne calcule rien. Il reformule
des faits calculés sans IA, et sa sortie est vérifiée avant d'être gardée.

## Chaîne

```text
simulation.json + nodes.geojson (+ cyber.json)
        │  faits.py : fiche de faits, sans IA
        ▼
faits (rubriques ETHANE) ──► note complète (export Markdown), sans IA
        │  redaction.py : <faits>…</faits> + consigne
        ▼
LLM local (Ollama, qwen2.5:3b) ──► résumé de 3 à 5 phrases
        │  vérification : nombres et codes ⊆ faits ?
        ├─ oui ─► gardé (« brouillon généré · à vérifier »)
        └─ non ─► nouvel essai (graines 0, 1, 2), puis résumé sans IA
```

| Quand | Ce qui est écrit |
|---|---|
| `cascadelab simulate`, bouton « Lancer », `cyber pont` | briefing sans IA (instantané) |
| `cascadelab briefing`, bouton « Rédiger avec le LLM local », `cyber demo` | résumé du LLM, vérifié |
| `cascadelab briefing --sans-llm` | briefing sans IA |

## 1. Faits (sans IA)

[`faits.py`](../cascadelab/ai/briefing/faits.py) ne lit que les fichiers produits
par le pipeline et le moteur : sites d'origine (nom, code, adresse OSM `addr:*`),
sites touchés par type, délais médians, remise en service et sa source (CAIDI ElCom
ou durée saisie), liens qui ont transmis la panne, personnes touchées (OFS STATPOP),
sites de santé et de secours touchés, cible compromise du cyber range.

Les rubriques suivent le message **ETHANE** de la doctrine JESIP (Joint Emergency
Services Interoperability Programme, Royaume-Uni, modèle M/ETHANE) : *Exact
location*, *Type of incident*, *Hazards*, *Access*, *Number of casualties*,
*Emergency services*. La lettre M (*Major incident declared*) est retirée :
déclarer un incident majeur est une décision des services, pas du simulateur. Ce que
le moteur ne calcule pas est écrit tel quel (« Accès et itinéraires : non simulés »),
sans estimation.

Correspondance avec le projet :

| ETHANE | Briefing | Fait calculé |
|---|---|---|
| E · Exact location | Lieu exact | zone, sites d'origine (adresse OSM), centre et rayon d'un événement local |
| T · Type of incident | Type d'incident | panne, événement local (cause commune) ou cyberattaque du lab |
| H · Hazards | Dangers (cascade) | sites touchés par type, délais, liens activés, remise en service |
| A · Access | Accès | arrêts de transport touchés ; itinéraires non simulés |
| N · Number of casualties | Personnes touchées | habitants touchés (OFS STATPOP), pas des victimes ; puis patients hospitalisés touchés (OFSP), exacts ou « au plus » |
| E · Emergency services | Services de secours et de santé | hôpitaux, cliniques, police, pompiers, ambulances touchés |

## 2. Résumé par le LLM

Le LLM tourne en local avec Ollama (profil Docker `ai`), comme le copilote SOC. Il
reçoit la consigne système de
[`redaction.py`](../cascadelab/ai/briefing/redaction.py) et les faits entre
`<faits>` et `</faits>`. Graine fixée (0, puis 1, puis 2) ; les autres valeurs
d'échantillonnage restent celles du modèle (aucune température choisie à la main).

Les faits contiennent des noms venus d'OSM, que tout le monde peut modifier : ils
sont délimités et la consigne dit qu'ils ne sont que des données (*spotlighting* par
délimiteurs, Hines et al. 2024 ; injection indirecte : Greshake et al. 2023). Aucun
journal du cyber range n'entre dans le briefing : seuls le nom de la cible (fichier
`target.yaml` du dépôt) et l'outil qui l'a détectée y figurent.

## 3. Vérification des chiffres

Mesure : la *precision-source* de Nan et al. (2021), part des entités du résumé qu'on
retrouve dans la source :

$$\text{prec}_s = \frac{|\,\mathcal{N}(\text{résumé}) \cap \mathcal{N}(\text{faits})\,|}{|\,\mathcal{N}(\text{résumé})\,|}$$

Dans l'article, les entités sont les entités nommées (spaCy). Adaptation du projet,
signalée comme telle : 𝒩 = les nombres (formats suisse `1'200`, français `1 200`,
virgule décimale) et les codes de sites (`PST-QUA-01`), extraits par expression
régulière. Le résumé n'est gardé que si prec_s = 1 : un seul chiffre absent des faits
suffit à le rejeter. Chaque essai est gardé dans `briefing.json` (`verification` :
texte, precision_source, nombres et codes inconnus).

Limites connues : un nombre écrit en lettres (« trois sites ») ou un nom de lieu
inventé sans code ne sont pas détectés ; le texte reste un brouillon « à vérifier ».
La note exportée, elle, ne contient que les faits.

## 4. Essai sur le PC

```powershell
docker compose --profile ai up -d
docker compose exec ollama ollama pull qwen2.5:3b
uv run cascadelab simulate scenarios\exemple-panne-poste.yaml
uv run cascadelab briefing
uv run cascadelab map            # zone Briefing en bas à droite
```

Pas testé avec un vrai modèle dans le cloud (registry.ollama.ai bloqué) : les tests
utilisent un faux serveur Ollama et de faux résumés (corrects et inventés).

## Références

- JESIP, *Joint Doctrine: the interoperability framework*, modèle M/ETHANE.
  https://www.jesip.org.uk/methane
- Nan, F., Nallapati, R., Wang, Z., et al. (2021). *Entity-level Factual Consistency
  of Abstractive Text Summarization*. EACL 2021, 2727–2733.
  https://aclanthology.org/2021.eacl-main.235
- Hines, K., Lopez, G., Hall, M., et al. (2024). *Defending Against Indirect Prompt
  Injection Attacks With Spotlighting*. arXiv:2403.14720.
- Greshake, K., Abdelnabi, S., Mishra, S., et al. (2023). *Not what you've signed up
  for: compromising real-world LLM-integrated applications with indirect prompt
  injection*. AISec@CCS 2023, 79–90. https://arxiv.org/abs/2302.12173
