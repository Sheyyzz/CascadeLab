# CascadeLab

**Jumeau numérique des infrastructures critiques de Lausanne**, construit sur des
données publiques : un graphe des infrastructures, un moteur qui simule les
cascades de pannes, deux IA (un GNN rapide et un LLM de briefing) et un cyber
range isolé dont l'attaque déclenche la cascade.

> État : **structure du dépôt** posée selon le schéma d'architecture. Les
> fonctionnalités arrivent étape par étape (voir la feuille de route).

## Règles du projet

- **Données publiques uniquement.** Les dépendances entre sites ne sont pas
  publiques : elles sont estimées (zones de desserte par proximité, règles par
  type de site) et présentées comme telles.
- **Le cyber reste dans le lab.** Aucun scan ni test sur les vrais systèmes de la
  ville ou de ses opérateurs.
- **Pas de carte des points faibles en public.** Le code est ouvert ; la démo
  publique utilise des données floutées ou partiellement synthétiques.

Détails dans [SECURITY.md](SECURITY.md).

## Architecture

```mermaid
flowchart LR
    SRC["Sources ouvertes<br/>OSM · geo.admin · GTFS · OFS · swisstopo"]
    P["Pipeline de données<br/>nettoyage · dépendances estimées"]
    G["Graphe de la ville<br/>Neo4j · 4 types de dépendances"]
    E["Moteur de cascade<br/>Monte-Carlo · probabilités + délais"]
    M["Carte 3D<br/>deck.gl sur MapLibre"]
    subgraph CR["Cyber range isolé (Docker)"]
        A["Attaque émulée<br/>Caldera"] --> L["Lab<br/>plusieurs cibles"] --> D["Détection<br/>Wazuh · Suricata · Zeek"]
    end
    GNN["IA 1 · GNN"]
    LLM["IA 2 · LLM de briefing"]
    SRC --> P --> G --> E --> M
    D -- "machines compromises" --> G
    E -- "simulations" --> GNN --> M
    E -- "impact" --> LLM
```

Schéma complet et principes : [docs/architecture.md](docs/architecture.md).
Formules du moteur de cascade : [docs/moteur.md](docs/moteur.md).
Sources de données par couche (licence, fiabilité, limites) : [docs/sources.md](docs/sources.md).

| Bloc du schéma | Dossier |
|---|---|
| Sources ouvertes, pipeline de données | [`cascadelab/pipeline/`](cascadelab/pipeline/) |
| Graphe de la ville | [`cascadelab/graph/`](cascadelab/graph/) |
| Moteur de cascade | [`cascadelab/engine/`](cascadelab/engine/) |
| Carte 3D | [`map/`](map/) |
| IA 1 · GNN, IA 2 · LLM de briefing | [`cascadelab/ai/`](cascadelab/ai/) |
| Cyber range (lab, attaque, détection) | [`cyber-range/`](cyber-range/) |
| Lien cyber range → graphe | [`cascadelab/bridge/`](cascadelab/bridge/) |
| Modèle de données commun | [`cascadelab/core/`](cascadelab/core/) |
| Pilotage (commande, scénarios, API) | [`cascadelab/cli.py`](cascadelab/cli.py), [`scenarios/`](scenarios/), [`cascadelab/api/`](cascadelab/api/) |

## Structure du dépôt

```
CascadeLab/
├── cascadelab/              paquet Python, un sous-module par bloc du schéma
│   ├── core/                modèle commun : nœuds, 4 types de dépendances, scénario, impact
│   ├── pipeline/
│   │   ├── sources/         un plugin par source (osm, ofen, ofcom, gtfs, ofs, swisstopo)
│   │   ├── clean/           nettoyage
│   │   └── dependencies/    liens estimés automatiquement par règles
│   ├── graph/               stockage : export Parquet ou Neo4j
│   ├── engine/              Monte-Carlo, interface commune avec le GNN, runs rejouables
│   ├── ai/gnn/              IA 1 : GNN rapide (docs/gnn.md)
│   ├── ai/briefing/         IA 2 (Ollama local)
│   ├── bridge/              alertes du lab → panne dans le graphe
│   ├── api/                 API HTTP (étape 4)
│   └── cli.py               commande `cascadelab`
├── cities/                  une ville = un fichier YAML (aucune ville codée en dur)
├── config/                  valeurs par défaut + règles de dépendances communes
├── scenarios/               scénarios de cascade en YAML
├── map/                     carte 2D puis 3D
├── cyber-range/             ISOLÉ : compose et réseau séparés
│   ├── lab/                 une cible par sous-dossier (+ _modele/ pour en ajouter)
│   ├── attack/              MITRE Caldera
│   └── detection/           Wazuh, Suricata, Zeek, ML, copilote SOC
├── data/                    raw/ processed/ runs/ hors git, demo/ publique
├── docs/                    architecture, références, décisions (adr/)
├── tests/
└── docker-compose.yml       services par profils (core, ai)
```

## Principes de conception

- **Liens jamais faits à la main** : les dépendances sont estimées par les règles de
  [`config/dependency_rules.yaml`](config/dependency_rules.yaml).
- **Vocabulaire de Rinaldi (2001)** : 4 types de dépendances, pannes en cascade, en
  escalade et à cause commune (événement local), états de fonctionnement
  ([ADR 0005](docs/adr/0005-typologie-rinaldi.md)).
- **Aucune ville codée en dur** : tester Genève = ajouter `cities/geneve.yaml`,
  puis `cascadelab build --city geneve`. Les sources du plan sont nationales.
- **Pilotable automatiquement** : une commande enchaîne tout, les scénarios sont
  en YAML, et à l'étape 4 une alerte du lab déclenche la cascade sans intervention.
- **Plusieurs points d'entrée** dans le cyber range, reliés au graphe par sélecteurs.
- **Souple** : sources en plugins, Monte-Carlo et GNN interchangeables, Neo4j
  optionnel, Docker par profils, résultats rejouables.

Les décisions sont expliquées dans [docs/adr/](docs/adr/).

## Démarrage rapide

Prérequis : Python 3.11+, [uv](https://docs.astral.sh/uv/), Docker.

```bash
uv sync                                  # installe le projet
uv run cascadelab villes                 # villes configurées
uv run cascadelab config --city lausanne # configuration complète d'une ville
uv run cascadelab fetch --city lausanne  # sites OSM du quartier de démo (CHUV) → data/processed/
uv run cascadelab liens --city lausanne  # liens estimés entre les sites → dependencies.geojson
uv run cascadelab map --city lausanne    # carte 2D du quartier dans le navigateur (reste en local)
uv run pytest                            # tests
```

Toute la ville (contour officiel de la commune dans OSM) : `fetch --zone ville`.
Sans `--zone`, `liens`, `build`, `simulate` et `map` reprennent la zone du dernier
`fetch` de la ville ; sans `--city`, la ville est `lausanne` (ou `CASCADELAB_CITY`).

Autre ville, depuis la carte : icône loupe (onglet « Ville ») du rail de gauche, puis taper une
commune suisse (recherche swisstopo). Une commune pas encore préparée est ajoutée
(`cities/<ville>.yaml`, nom officiel swissBOUNDARIES3D) puis préparée en arrière-plan :
`fetch --zone ville`, `liens`, `build`, quelques minutes. La carte s'ouvre ensuite sur elle.

Démo de fin d'étape 2 (cascade sur toute la ville, personnes touchées), pas à pas :
[docs/demo-etape2.md](docs/demo-etape2.md).

GNN rapide (IA 1, étape 3) : `uv run cascadelab gnn entrainer` apprend à imiter le
Monte-Carlo sur des milliers de pannes simulées, puis `simulate --model gnn` ou
l'onglet Scénario de la carte (« 4 · Moteur ») répondent en moins d'une
milliseconde. Méthode, sources et mesures : [docs/gnn.md](docs/gnn.md).

LLM de briefing (étape 3, IA 2) : chaque simulation écrit une note de crise sans IA
(faits du moteur, rubriques ETHANE) ; `uv run cascadelab briefing` fait écrire le
résumé par un LLM local (Ollama, `qwen2.5:3b`), dont chaque chiffre est vérifié
contre les faits. Zone « Briefing » de la carte, bouton « Exporter ». Détails :
[docs/briefing.md](docs/briefing.md).

```bash
docker compose --profile ai up -d                 # Ollama en local (127.0.0.1:11434)
docker compose exec ollama ollama pull qwen2.5:3b # une fois (~2 Go)
uv run cascadelab simulate scenarios/exemple-panne-poste.yaml
uv run cascadelab briefing                        # --sans-llm : faits seulement
```

Cyber range (étape 4, Docker requis) : `uv run cascadelab cyber demo` joue
l'attaque dans le lab isolé, la détecte et déclenche la cascade ; onglet
« Cyber range » de la carte. Pas à pas : [docs/demo-etape4.md](docs/demo-etape4.md).

```bash
cp .env.example .env
docker compose --profile core up -d      # Neo4j sur http://localhost:7474
```

## Feuille de route

Environ 26 semaines à 5–8 h par semaine, à partir de janvier 2027. Chaque étape
finit par une démo publiable.

| Étape | Semaines | À construire | Démo de fin d'étape |
|---|---|---|---|
| 1 | S1–6 | Un quartier, énergie + santé ; pipeline ; graphe ; propagation simple ; carte 2D | Panne d'un poste électrique → services de santé touchés |
| 2 | S7–12 | Toute la ville, toutes les couches ; Monte-Carlo vectorisé ; carte 3D | Cascade à l'échelle de Lausanne, avec le nombre de personnes touchées |
| 3 | S13–18 | GNN entraîné sur les simulations, comparé au Monte-Carlo ; LLM de briefing local | Prédiction en temps réel et note de crise générée |
| 4 | S19–24 | Cyber range ; Caldera ; Wazuh, Suricata, Zeek ; anomalies ML ; copilote SOC ; test d'injection de prompt ; connexion au graphe | Attaque dans le lab → nœud IT compromis → cascade sur la carte |
| Finition | S25–26 | README, vidéo de démo, rapport technique de 4 à 6 pages | Dépôt GitHub public |

## Points à revoir

- **Seuil de 40 km entre santé et antennes** (`sante-depend-antennes` dans
  [config/dependency_rules.yaml](config/dependency_rules.yaml)). Valeur de
  Mühlhofer et al. 2023, Table C.3, dép. 5 : les auteurs la décrivent comme une
  « sophisticated guess » (« a generous diameter of a cell site »), calée sur leur cas
  de la Floride. À Lausanne, elle relie chaque hôpital ou clinique à environ
  3 000 antennes : la dépendance ne coupe presque jamais le réseau. La règle est donc
  **désactivée par défaut** (`enabled: false`) ; on l'active seulement pour le test de
  sensibilité. Il faudra une valeur suisse sourcée pour l'activer. Détails :
  [docs/liens-automatiques.md](docs/liens-automatiques.md).

## Pistes futures (hors du plan, optionnelles)

- **Pilotage en langage naturel**, « comme Lovable » : une interface web avec la
  carte et un chat. On écrit « construis Genève » ou « lance une attaque sur la
  station de pompage », et un agent LLM local traduit la demande en appels à
  l'API. À ajouter seulement après l'étape 4, en réutilisant l'API et Ollama.
  L'agent ne pourrait viser que les cibles du lab.
- **Autres villes suisses** (Genève…) grâce à la configuration par ville.
- **Nouvelles cibles du lab** : poste électrique en IEC 104 ou DNP3 (le lab
  utilise Modbus), bâtiment hospitalier (BACnet), réseau télécoms.

## Références

Lectures par module : [docs/references.md](docs/references.md).
