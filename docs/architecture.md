# Architecture

Même schéma que le plan du projet (page 2). Orange : cyber range isolé ·
violet : IA · bleu : prochaine étape.

```mermaid
flowchart LR
    subgraph SRC["Sources ouvertes"]
        S1["OSM : électricité, eau, santé"]
        S2["map.geo.admin.ch : antennes"]
        S3["GTFS : métro m1/m2, bus"]
        S4["OFS : population par hectare"]
        S5["swisstopo : bâtiments 3D"]
    end

    P["Pipeline de données<br/>Python · nettoyage<br/>dépendances estimées"]
    G["Graphe de la ville<br/>Neo4j · milliers de nœuds<br/>4 types de dépendances"]
    E["Moteur de cascade<br/>Monte-Carlo vectorisé<br/>probabilités + délais"]
    M["Carte 3D de Lausanne<br/>deck.gl ou CesiumJS"]

    subgraph CR["Cyber range isolé (Docker), jamais sur les vrais systèmes"]
        L["Lab Docker<br/>plusieurs cibles : IT communal,<br/>station de pompage (Modbus)…"]
        A["Attaque émulée<br/>MITRE Caldera · ATT&CK"]
        D["Détection<br/>Wazuh · Suricata · Zeek<br/>anomalies ML + copilote SOC"]
    end

    GNN["IA 1 · GNN<br/>impact en millisecondes"]
    LLM["IA 2 · LLM de briefing<br/>note de crise (Ollama)"]

    SRC --> P --> G --> E --> M
    A --> L --> D
    D -- "machines compromises (bridge)" --> G
    E -- "milliers de simulations" --> GNN
    GNN --> M
    E -- "impact" --> LLM

    classDef cyber fill:#fde2c8,stroke:#e8740c
    classDef ia fill:#e6dcf7,stroke:#7c4dcc
    classDef next fill:#d6e6fa,stroke:#2f6fca
    class L,A,D cyber
    class GNN,LLM ia
    class P,G,E next
```

## Où vit chaque bloc

| Bloc du schéma | Dossier | Étape |
|---|---|---|
| Sources ouvertes | `cascadelab/pipeline/sources/` (un plugin par source) | 1–2 |
| Pipeline de données | `cascadelab/pipeline/` + `config/dependency_rules.yaml` | 1 |
| Graphe de la ville | `cascadelab/graph/` (Neo4j ou export Parquet) | 1 |
| Moteur de cascade | `cascadelab/engine/` | 1–2 |
| Carte 3D | `map/` | 1–2 |
| IA 1 · GNN | `cascadelab/ai/gnn/` | 3 |
| IA 2 · LLM de briefing | `cascadelab/ai/briefing/` | 3 |
| Lab Docker, attaque, détection | `cyber-range/` | 4 |
| Machines compromises → graphe | `cascadelab/bridge/` | 4 |
| Pilotage | `cascadelab/cli.py`, `scenarios/`, `cascadelab/api/` | 1–4 |

## Principes

1. **Un modèle de données commun** (`cascadelab/core/model.py`) partagé par tous les modules.
2. **Liens jamais saisis à la main** : estimés par les règles de `config/dependency_rules.yaml`.
3. **Aucune ville codée en dur** : une ville = `cities/<ville>.yaml`.
4. **Sources en plugins**, activées par la config de la ville.
5. **Moteur interchangeable** : Monte-Carlo et GNN ont la même interface (`engine/base.py`).
6. **Neo4j optionnel** : le graphe s'exporte aussi en Parquet (tests, CI, simulations).
7. **Résultats rejouables** : scénario, version des données et graine enregistrés (`engine/runs.py`).
8. **Cyber range isolé** : compose et réseau séparés, plusieurs cibles, reliées par sélecteurs.
9. **Pilotable automatiquement** : commande `cascadelab`, scénarios YAML, puis API.

Les décisions détaillées sont dans [`adr/`](adr/).
