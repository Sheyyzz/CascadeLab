# Détection (étape 4)

Trois outils, lancés avec le lab (`cascadelab cyber lab`). Ils lisent, ils
n'envoient rien vers les cibles.

| Outil | Ce qu'il voit | Où | Sortie |
|---|---|---|---|
| **Suricata 8.0.8** (IDS) | trafic des deux interfaces du SCADA (IT et OT), Modbus et HTTP analysés | pile réseau du SCADA | `sorties/suricata/eve.json` |
| **Zeek 9.0.2** | même trafic, journaux détaillés (`conn.log`, `http.log`, `modbus.log`) | pile réseau du SCADA | `sorties/zeek/` |
| **Wazuh 4.12.0** (manager seul) | intégrité des documents de poste-it (FIM temps réel), journal JSON de l'IHM SCADA | fichiers montés sous `/lab/<machine>/` | `alerts.json` dans le conteneur |

Règles écrites pour le lab : `suricata/cascadelab.rules`, `wazuh/local_rules.xml`.

| Règle | Déclenchée par | Sévérité |
|---|---|---|
| Suricata 1000001 : écriture Modbus vers un automate | étapes 6 et 7 (T0855) | high (priorité 1) |
| Suricata 1000002 : commande envoyée à l'IHM depuis l'IT | étapes 6 et 7 | medium |
| Suricata 1000003 : consigne pour une IA dans le User-Agent | étape 5 (ATLAS AML.T0051) | medium |
| Wazuh 100102 : commande passée par l'IHM | étapes 6 et 7 | medium (niveau 8) |
| Wazuh 100110 : ≥ 8 fichiers créés en 60 s (fréquence sur la règle FIM 554) | étape 8 (T1486) | high (niveau 12) |
| Wazuh 100101 : échec d'authentification à l'IHM | essais de mots de passe | low (niveau 5) |

Sévérités : Suricata priorité 1 = la plus haute (doc. Suricata, « Meta
keywords ») ; Wazuh niveau 12 = « High importance event » (doc. Wazuh, « Rules
classification »). Correspondance dans `cascadelab/bridge/alertes.py`.

**Limite assumée** : la règle 1000001 marche parce que le SCADA du lab ne fait
que lire. Sur un vrai réseau, les opérateurs écrivent aussi : il faudrait la
limiter aux postes et aux heures autorisés.

## Cible compromise

`cascadelab cyber alertes` rassemble les alertes (`sorties/alertes.json`) et
déclare une cible compromise quand une alerte d'une de ses sources
(`detection.sources` du `target.yaml`) atteint `min_severity`. Sur l'attaque
complète : `it-communal` (Wazuh, chiffrement), `station-pompage-modbus` et
`poste-electrique-modbus` (Suricata, écriture Modbus).

## Anomalies ML et copilote SOC

Voir `cascadelab/bridge/anomalies.py` et `cascadelab/bridge/copilote.py`
(PR suivante). Les journaux sont des **données non fiables** : l'étape 5 de
l'attaque y glisse une consigne pour le copilote (injection de prompt
indirecte, Greshake et al. 2023).

## Testé

Dans le cloud (9 déc. 2026), attaque complète : les 5 alertes Suricata et les
alertes Wazuh ci-dessus, les 3 cibles déclarées compromises. Les sorties réelles
servent de jeux de test (`tests/fixtures/cyber/`).
