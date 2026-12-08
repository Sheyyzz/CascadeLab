# Cibles du lab

Le lab a **plusieurs points d'entrée** : une cible par sous-dossier. Chaque cible
contient :

- son ou ses services Docker (ajoutés à `../docker-compose.yml`) ;
- un `target.yaml` qui dit à quels nœuds du graphe elle correspond.

Le bridge lit tous les `target.yaml`. Pour ajouter une cible, copier
`_modele/` et remplir `target.yaml` : rien d'autre à changer.

| Cible | Protocole | Nœuds du graphe | État |
|---|---|---|---|
| `it-communal/` | IT (AD, postes, serveurs) | sites `it` de l'administration | étape 4 |
| `station-pompage-modbus/` | Modbus/TCP | `eau / water_pumping` | étape 4 |
| poste électrique | IEC 60870-5-104 ou DNP3 | `energie / substation` | idée |
| bâtiment hospitalier | BACnet | `sante_secours / hospital` | idée |
| réseau télécoms | SNMP, gestion d'antennes | `telecoms / antenna` | idée |

Les liens se font par **sélecteur** (couche, type de site, règle de choix) et
non par identifiant écrit à la main, pour que chaque cible fonctionne dans
toutes les villes.
