# Cyber range isolé (étape 4)

Lab Docker où une attaque émulée compromet une machine, est détectée, puis
déclenche la cascade dans le graphe de la ville. **Tout reste dans le lab** :
aucun scan ni test sur les vrais systèmes de la ville ou de ses opérateurs
(voir [SECURITY.md](../SECURITY.md)).

| Dossier | Rôle |
|---|---|
| `lab/` | Les cibles, une par sous-dossier. Plusieurs points d'entrée possibles. |
| `attack/` | MITRE Caldera, chaînes ATT&CK, faux chiffrement inoffensif |
| `detection/` | Wazuh, Suricata, Zeek, détection d'anomalies ML, copilote SOC |
| `docker-compose.yml` | Réseau `internal`, séparé du compose principal |

Le lien avec le graphe est fait par [`cascadelab/bridge`](../cascadelab/bridge/__init__.py).
