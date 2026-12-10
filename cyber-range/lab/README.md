# Cibles du lab

Le lab a **plusieurs points d'entrée** : une cible par sous-dossier. Chaque cible
a un `target.yaml` qui dit :

- quelles machines du lab elle regroupe (`hosts`, adresses fixes de `../docker-compose.yml`) ;
- à quels nœuds du graphe elle correspond (`graph_nodes`, par sélecteur) ;
- quelles alertes confirment sa compromission (`detection`).

Le bridge lit tous les `target.yaml` (les dossiers commençant par `_` sont
ignorés). Pour ajouter une cible : copier `_modele/`, remplir `target.yaml`,
ajouter le service au compose. Rien d'autre à changer.

| Cible | Machines | Protocole | Nœuds du graphe |
|---|---|---|---|
| `it-communal/` | `poste-it`, `scada` | IT (HTTP, fichiers) | aucun (emplacement non public) |
| `station-pompage-modbus/` | `plc-pompage` | Modbus/TCP | `eau / water_pumping` |
| `poste-electrique-modbus/` | `rtu-poste` | Modbus/TCP | `energie / substation` |
| `hopital-rancongiciel/` | `poste-hopital` | IT (rançongiciel) | `sante_secours / hospital` |
| réseau télécoms | | SNMP | `telecoms / antenna` (idée) |

Les liens se font par **sélecteur** (couche, type de site, règle de choix) et
non par identifiant écrit à la main, pour que chaque cible fonctionne dans
toutes les villes.

## Code commun (`_commun/`)

Bibliothèque standard Python seulement, aucune image à construire :

- `modbus.py` : Modbus/TCP minimal (fonctions 1, 3, 5, 6), d'après la
  spécification Modbus V1.1b3 et le guide TCP/IP V1.0b ;
- `automate.py` : automate émulé (rôle `pompage` ou `poste`), état dans
  `../sorties/etat/` ;
- `scada.py` : scrutation Modbus + IHM web (authentification Basic), journal JSON
  dans `../sorties/journaux/` ;
- `poste_it.py` : poste IT, deux profils (variable `PROFIL`) : `communal`
  (employé, identifiants SCADA laissés sur le bureau, pivot vers l'OT) et
  `hopital` (secrétariat, dossiers patients, cible du rançongiciel) ; agent Caldera.

## Isolation (vérifiée)

Depuis `poste-it` : pas de résolution DNS ni d'accès à internet, et le réseau OT
(`10.20.0.0/24`) est injoignable ; seul le SCADA l'atteint.
